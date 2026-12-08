#!/usr/bin/env python3
"""Mechanical argument-inventory aid for a manuscript (stdlib only).

Usage:
    python3 logic_inventory.py <manuscript.txt|md> [--json <out.json>] [--terms term1,term2]

What it does (mechanical layer only — logical verdicts are judged by
the reviewer against the argument map, see SKILL.md):
  1. splits the manuscript into sections (English and Chinese
     heading aliases) and sentences, assigning every sentence a
     stable anchor: MS §<section> ¶<paragraph> S<sentence> plus
     character offset;
  2. inventories claim-like sentences: sentences carrying modal,
     causal, evidential or conclusive markers (proves / causes /
     therefore / suggests / may / 证明 / 因此 / 可能 ...), each
     with its markers and a mechanical strength tag
     (strong / hedged / neutral);
  3. flags strength-escalation candidates: strong or absolute
     wording (all / never / proves / 证明 / 所有 ...) in the
     abstract or conclusion while the results section uses hedged
     or associational language for the same topic words;
  4. tracks repeated key terms (quoted terms, defined terms, or
     --terms overrides) and flags divergent surrounding
     definitions/contexts as equivocation candidates;
  5. flags circularity candidates: a conclusive sentence whose
     content words largely repeat an earlier claim sentence with
     no intervening number, table/figure reference or citation
     marker between them.

This script is an inventory aid, NOT a verdict. A flag means
"a human reviewer should look here", never "a defect exists":
intentional controls, explicitly marked hypotheticals and
reported views of other authors routinely trip these markers
and are not defects. Every flag must pass the steelman test in
SKILL.md before it becomes a finding.

Exit code: 0 when the inventory ran; 2 on input/IO errors.
Flags alone never fail the run.
"""
import argparse
import json
import re
import sys
from collections import Counter, defaultdict

SECTION_ALIASES = [
    ("abstract", ["abstract", "摘要"]),
    ("introduction", ["introduction", "background", "引言", "绪论", "背景"]),
    ("methods", ["methods", "methodology", "materials and methods",
                 "experimental", "方法", "材料与方法", "实验方法"]),
    ("results", ["results", "findings", "结果"]),
    ("discussion", ["discussion", "讨论"]),
    ("conclusion", ["conclusion", "conclusions", "结论", "总结"]),
    ("references", ["references", "bibliography", "参考文献"]),
]

STRONG_MARKERS = [
    "proves", "prove", "proven", "demonstrates", "demonstrate",
    "establishes", "confirms", "conclusively", "definitively",
    "certainly", "undoubtedly", "always", "never", "all ", "every",
    "none", "no effect", "causes", "caused", "causal",
    "证明", "证实", "必然", "所有", "全部", "从不", "绝不", "导致", "确证",
]
HEDGED_MARKERS = [
    "may", "might", "could", "suggests", "suggest", "indicates",
    "indicate", "associated", "association", "correlated",
    "correlation", "likely", "probably", "possibly", "appears",
    "seems", "tends", "preliminary",
    "可能", "提示", "表明", "相关", "关联", "倾向", "初步", "也许",
]
CAUSAL_MARKERS = [
    "causes", "caused", "leads to", "led to", "results in",
    "resulted in", "improves", "improved", "reduces", "reduced",
    "increases", "increased", "enhances", "because", "due to",
    "导致", "引起", "改善", "提高", "降低", "由于", "因为",
]
CONCLUSIVE_MARKERS = [
    "therefore", "thus", "hence", "consequently", "in conclusion",
    "overall", "taken together", "we conclude", "this shows",
    "this proves", "综上", "因此", "所以", "由此", "结论是",
]
EVIDENCE_MARKERS = [
    "table", "figure", "fig.", "p =", "p <", "p>", "n =", "%",
    "表", "图", "[",
]
ABSOLUTE_TERMS = [
    "all", "every", "never", "always", "none", "any", "proves",
    "proof", "certain", "guarantee",
    "所有", "一切", "从不", "必然", "证明", "任何",
]

STOPWORDS = set(
    "the a an and or of to in on for with by is are was were be been "
    "being this that these those it its as at from we our their they "
    "than then but not no also more most other into over under between "
    "study studies paper results result show shows showed using used "
    "use per each both which who whom what when where how can could "
    "may might should would will shall do does did done have has had "
    "having".split()
)

SENTENCE_SPLIT = re.compile(r"(?<=[.!?。！？])\s+")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*\S)\s*$")
BARE_HEADING = re.compile(
    r"^\s*(abstract|introduction|background|methods|methodology|"
    r"materials and methods|results|findings|discussion|conclusions?|"
    r"references|bibliography|摘要|引言|绪论|背景|方法|材料与方法|"
    r"结果|讨论|结论|总结|参考文献)\s*[:：]?\s*$", re.I)
DEFINITION = re.compile(
    r"(?P<term>[A-Za-z][A-Za-z\- ]{1,40}?|[\u4e00-\u9fff]{2,12}?)\s*"
    r"(?:is defined as|refers to|is operationali[sz]ed as|means|"
    r"定义为|是指|指的是|操作化为)\s*(?P<def>[^.;。；]{3,120})", re.I)
QUOTED_TERM = re.compile(r"[\"“'‘]([A-Za-z][A-Za-z\- ]{1,40}?)[\"”'’]")


def section_of(heading_text):
    h = heading_text.strip().lower()
    for canonical, aliases in SECTION_ALIASES:
        for a in aliases:
            if h == a or h.startswith(a + " ") or h.startswith(a + ":") \
                    or h.startswith(a + "：") or h.endswith(" " + a):
                return canonical
    return None


def split_sections(text):
    """Return list of (section_name, [(para_idx, para_text, offset)])."""
    sections = []
    current_name = "frontmatter"
    current = []
    offset = 0
    for raw_para in re.split(r"\n\s*\n", text):
        para = raw_para.strip()
        start = text.find(raw_para, offset)
        if start >= 0:
            offset = start + len(raw_para)
        if not para:
            continue
        m = HEADING.match(para) or BARE_HEADING.match(para)
        if m:
            name = section_of(m.group(1))
            if name:
                if current:
                    sections.append((current_name, current))
                current_name = name
                current = []
                continue
            # Non-section heading: keep as its own named block.
            if current:
                sections.append((current_name, current))
            current_name = "other:" + m.group(1).strip()[:40]
            current = []
            continue
        current.append((len(current) + 1, para.replace("\n", " "),
                        start if start >= 0 else 0))
    if current:
        sections.append((current_name, current))
    return sections


def content_words(sentence):
    words = re.findall(r"[A-Za-z][A-Za-z\-]{2,}", sentence.lower())
    return [w for w in words if w not in STOPWORDS]


def markers_in(sentence, lexicon):
    low = sentence.lower()
    hits = []
    for m in lexicon:
        mm = m.strip()
        if mm.isascii() and mm.replace(" ", "").replace(".", "").isalpha():
            if re.search(r"\b" + re.escape(mm) + r"\b", low):
                hits.append(m)
        elif mm in low or mm in sentence:
            hits.append(m)
    return hits


def strength_of(sentence):
    strong = markers_in(sentence, STRONG_MARKERS)
    hedged = markers_in(sentence, HEDGED_MARKERS)
    if strong and not hedged:
        return "strong", strong, hedged
    if hedged and not strong:
        return "hedged", strong, hedged
    if strong and hedged:
        return "mixed", strong, hedged
    return "neutral", strong, hedged


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("manuscript")
    ap.add_argument("--json", dest="json_out")
    ap.add_argument("--terms", help="comma-separated key terms to track")
    args = ap.parse_args()

    try:
        with open(args.manuscript, encoding="utf-8") as f:
            text = f.read()
    except OSError as e:
        print(json.dumps({"error": str(e), "pass": False},
                         ensure_ascii=False))
        return 2

    sections = split_sections(text)
    sentences = []  # dicts with anchor, section, text, markers
    for sec_name, paras in sections:
        for p_idx, para, p_off in paras:
            parts = [s.strip() for s in SENTENCE_SPLIT.split(para)
                     if s.strip()]
            for s_idx, sent in enumerate(parts, 1):
                strength, strong, hedged = strength_of(sent)
                causal = markers_in(sent, CAUSAL_MARKERS)
                conclusive = markers_in(sent, CONCLUSIVE_MARKERS)
                claim_like = bool(strong or hedged or causal or conclusive)
                sentences.append({
                    "anchor": f"MS §{sec_name} ¶{p_idx} S{s_idx}",
                    "section": sec_name,
                    "paragraph": p_idx,
                    "sentence": s_idx,
                    "offset": p_off,
                    "text": sent,
                    "claim_like": claim_like,
                    "strength": strength,
                    "strong_markers": strong,
                    "hedged_markers": hedged,
                    "causal_markers": causal,
                    "conclusive_markers": conclusive,
                    "absolute_terms": markers_in(sent, ABSOLUTE_TERMS),
                })

    claims = [s for s in sentences if s["claim_like"]]
    for i, c in enumerate(claims, 1):
        c["claim_id"] = f"C{i:03d}"

    # --- strength-escalation candidates ---
    results_hedged_words = Counter()
    for s in sentences:
        if s["section"] == "results" and s["strength"] in ("hedged", "mixed"):
            results_hedged_words.update(set(content_words(s["text"])))
    escalation = []
    for c in claims:
        if c["section"] in ("abstract", "conclusion") and \
                c["strength"] in ("strong", "mixed") and c["absolute_terms"]:
            shared = [w for w in set(content_words(c["text"]))
                      if results_hedged_words.get(w, 0) >= 1]
            if shared:
                escalation.append({
                    "claim_id": c["claim_id"],
                    "anchor": c["anchor"],
                    "section": c["section"],
                    "absolute_terms": c["absolute_terms"],
                    "shared_topic_words_with_hedged_results": sorted(shared)[:12],
                    "note": "strong/absolute wording here; results "
                            "language on shared topic words is hedged "
                            "— reviewer: compare the two strengths",
                })

    # --- key-term divergence (equivocation candidates) ---
    tracked = {}
    if args.terms:
        for t in args.terms.split(","):
            t = t.strip()
            if t:
                tracked[t.lower()] = t
    definitions = defaultdict(list)
    for s in sentences:
        for m in DEFINITION.finditer(s["text"]):
            term = m.group("term").strip(" ,，")
            # Keep the last noun-ish chunk of the captured term.
            term = term.split()[-1] if " " in term else term
            definitions[term.lower()].append({
                "anchor": s["anchor"], "section": s["section"],
                "definition": m.group("def").strip()})
            tracked.setdefault(term.lower(), term)
        for m in QUOTED_TERM.finditer(s["text"]):
            t = m.group(1).strip()
            if len(t.split()) <= 4:
                tracked.setdefault(t.lower(), t)

    term_flags = []
    for low, display in sorted(tracked.items()):
        occ = [s for s in sentences
               if re.search(r"\b" + re.escape(low) + r"\b",
                            s["text"].lower()) or low in s["text"]]
        if len(occ) < 3:
            continue
        defs = definitions.get(low, [])
        # Context divergence: split occurrences by section, compare
        # the top context words of the first half vs the second half.
        half = len(occ) // 2
        def ctx(group):
            c = Counter()
            for s in group:
                c.update(w for w in set(content_words(s["text"]))
                         if w != low)
            return {w for w, n in c.items() if n >= 2}
        early, late = ctx(occ[:half]), ctx(occ[half:])
        jaccard = (len(early & late) / len(early | late)
                   if (early | late) else 1.0)
        divergent_defs = False
        if len(defs) >= 2:
            dwords = [set(content_words(d["definition"])) for d in defs]
            if len(dwords[0] & dwords[-1]) <= 1 and \
                    len(dwords[0] | dwords[-1]) >= 4:
                divergent_defs = True
        if divergent_defs or (jaccard < 0.15 and early and late):
            term_flags.append({
                "term": display,
                "occurrences": len(occ),
                "anchors": [s["anchor"] for s in occ][:10],
                "definitions_found": defs,
                "context_jaccard_early_vs_late": round(jaccard, 3),
                "early_context_words": sorted(early)[:10],
                "late_context_words": sorted(late)[:10],
                "note": "same term, divergent definitions or "
                        "surrounding context — reviewer: check for "
                        "meaning shift (equivocation candidate)",
            })

    # --- circularity candidates ---
    circular = []
    claim_words = [(c, set(content_words(c["text"]))) for c in claims]
    for j, (c, words) in enumerate(claim_words):
        if not c["conclusive_markers"] or len(words) < 4:
            continue
        for prev, pwords in claim_words[:j]:
            if prev["section"] == c["section"]:
                continue
            overlap = len(words & pwords) / max(len(words), 1)
            if overlap >= 0.6:
                between = sentences[sentences.index(prev) + 1:
                                    sentences.index(c)]
                has_evidence = any(
                    markers_in(s["text"], EVIDENCE_MARKERS)
                    or re.search(r"\d", s["text"]) for s in between)
                if not has_evidence:
                    circular.append({
                        "claim_id": c["claim_id"],
                        "anchor": c["anchor"],
                        "repeats_claim_id": prev["claim_id"],
                        "repeats_anchor": prev["anchor"],
                        "word_overlap": round(overlap, 3),
                        "note": "conclusion largely restates an "
                                "earlier claim with no number, table/"
                                "figure or citation marker between — "
                                "reviewer: check for circular support",
                    })
                break

    by_section = Counter(s["section"] for s in sentences)
    strength_by_section = defaultdict(Counter)
    for c in claims:
        strength_by_section[c["section"]][c["strength"]] += 1

    report = {
        "tool": "logic_inventory.py (inventory aid, not a verdict)",
        "manuscript": args.manuscript,
        "sections_found": dict(by_section),
        "sentences_total": len(sentences),
        "claim_like_sentences": len(claims),
        "strength_by_section": {k: dict(v) for k, v in
                                sorted(strength_by_section.items())},
        "claim_inventory": claims,
        "strength_escalation_candidates": escalation,
        "key_term_divergence_candidates": term_flags,
        "circularity_candidates": circular,
        "disclaimer": "Flags are look-here candidates for the "
                      "steelman test in SKILL.md; they are not "
                      "findings and not defects by themselves.",
        "pass": True,
    }

    out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as f:
            f.write(out + "\n")
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
