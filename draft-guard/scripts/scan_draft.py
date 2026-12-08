#!/usr/bin/env python3
"""Scan a drafted discussion for redundant defensive expressions.

Verification aid for the discussion-draft-guard skill: prevention
happens at claim-planning time; this script only checks the result.

Checks (Chinese + English):
  1. Stacked hedges      -- a sentence carrying >= 2 hedge markers
  2. Empty qualifiers    -- intensifiers that add no information
                            (statistical "显著" next to a p-value is exempt)
  3. Disclaimer chains   -- self-evaluative apologies, inflate-then-deny,
                            "不排除...可能性" style constructions
  4. Per-claim hedge counts (sentence level), printed for every sentence
  5. With --record: limitation sentences whose key terms never appear
     in the record text (candidate groundless doubts)

Usage:
  python3 scan_draft.py DRAFT_FILE [--record RECORD_FILE] [--json]

Exit codes: 0 = no flags, 1 = flags found, 2 = usage / IO error.
Stdlib only. No network.
"""

import argparse
import json
import re
import sys

# ---------------------------------------------------------------- lexicons
HEDGES_ZH = [
    "可能", "或许", "也许", "大概", "似乎", "在某种程度上", "某种程度上",
    "一定程度上", "某种意义上", "相对而言", "总体而言", "大致", "倾向于",
    "初步", "尚不", "未必", "不一定", "某种", "或多或少", "不排除",
]
HEDGES_EN = [
    "may", "might", "could", "perhaps", "possibly", "potentially",
    "seems", "appears", "suggests", "somewhat", "relatively",
    "to some extent", "in some sense", "tends to", "likely",
]

EMPTY_QUALIFIERS_ZH = [
    "非常显著地", "极其", "非常", "十分", "极大", "巨大", "关键发现",
    "重要发现", "显著地", "明显地", "毫无疑问", "毋庸置疑", "众所周知",
]
EMPTY_QUALIFIERS_EN = [
    "very", "extremely", "highly significant", "crucial finding",
    "key finding", "undoubtedly", "clearly demonstrates", "remarkably",
]

DISCLAIMER_PATTERNS = [
    (r"敬请.{0,6}谅解", "self-evaluative apology"),
    (r"存在诸多不足", "self-evaluative framing"),
    (r"只是初步尝试", "self-evaluative framing"),
    (r"遗憾的是", "self-evaluative framing"),
    (r"不排除.{0,30}可能性", "speculative disclaimer chain"),
    (r"当然.{0,40}(并不|并非|不是)", "inflate-then-deny"),
    (r"保持谨慎", "vague caution urging"),
    (r"仍需.{0,10}谨慎(对待|解读)", "vague caution urging"),
    (r"we (do not|don't) (claim|believe|argue)", "inflate-then-deny"),
    (r"cannot be ruled out", "speculative disclaimer chain"),
    (r"should be interpreted with caution", "vague caution urging"),
    (r"please forgive|we apologize", "self-evaluative apology"),
]

LIMITATION_MARKERS = [
    "局限", "不足", "缺陷", "限制", "未控制", "未测量", "未纳入",
    "limitation", "limited by", "shortcoming", "weakness",
]

# Terms that make a limitation "grounded" if they appear in the record.
LIMITATION_TERMS = [
    "单中心", "多中心", "非随机", "随机", "盲法", "样本量", "随访",
    "混杂", "饮食", "季节", "single-center", "single-centre",
    "non-randomized", "randomized", "blinding", "sample size",
    "follow-up", "confounding", "diet", "season",
]

PVALUE_RE = re.compile(r"p\s*[<=>]\s*0?\.\d+|p\s*=\s*0?\.\d+", re.I)
SENT_SPLIT_RE = re.compile(r"(?<=[。！？.!?])\s*")


def split_sentences(text):
    text = re.sub(r"\s+", " ", text.strip())
    if not text:
        return []
    # protect decimal numbers (8.2, 0.002) from sentence splitting
    text = re.sub(r"(\d)\.(\d)", r"\1<DEC>\2", text)
    parts = [s.strip().replace("<DEC>", ".")
             for s in SENT_SPLIT_RE.split(text) if s.strip()]
    return parts


def count_hedges(sentence):
    low = sentence.lower()
    hits = []
    rest = sentence
    # longest-first with span removal so 在某种程度上 counts once,
    # not as 在某种程度上 + 某种程度上 + 某种
    for h in sorted(HEDGES_ZH, key=len, reverse=True):
        if h in rest:
            hits.append(h)
            rest = rest.replace(h, "")
    for h in HEDGES_EN:
        if re.search(r"\b" + re.escape(h) + r"\b", low):
            hits.append(h)
    return hits


def find_empty_qualifiers(sentence):
    hits = []
    has_p = bool(PVALUE_RE.search(sentence))
    for q in EMPTY_QUALIFIERS_ZH:
        if q in sentence:
            # statistical 显著地/非常显著地 next to a p-value carries
            # information; exempt those two in that case only.
            if has_p and q in ("显著地", "非常显著地"):
                continue
            hits.append(q)
    low = sentence.lower()
    for q in EMPTY_QUALIFIERS_EN:
        if re.search(r"\b" + re.escape(q) + r"\b", low):
            hits.append(q)
    return hits


def find_disclaimers(sentence):
    hits = []
    for pat, label in DISCLAIMER_PATTERNS:
        if re.search(pat, sentence, re.I):
            hits.append(label)
    return hits


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("draft", help="drafted discussion text file (UTF-8)")
    ap.add_argument("--record", help="research record / ledger file; "
                    "enables groundless-limitation check")
    ap.add_argument("--json", action="store_true", help="emit JSON report")
    args = ap.parse_args()

    try:
        with open(args.draft, encoding="utf-8") as f:
            draft = f.read()
    except OSError as e:
        print(f"error: cannot read draft: {e}", file=sys.stderr)
        return 2

    record = None
    if args.record:
        try:
            with open(args.record, encoding="utf-8") as f:
                record = f.read()
        except OSError as e:
            print(f"error: cannot read record: {e}", file=sys.stderr)
            return 2

    sentences = split_sentences(draft)
    report = {
        "sentences": len(sentences),
        "flags": [],
        "per_sentence_hedges": [],
    }

    for i, s in enumerate(sentences, 1):
        hedges = count_hedges(s)
        report["per_sentence_hedges"].append(
            {"sentence": i, "hedge_count": len(hedges), "hedges": hedges})
        if len(hedges) >= 2:
            report["flags"].append({
                "sentence": i, "type": "stacked_hedges",
                "detail": f"{len(hedges)} hedges in one claim: "
                          + ", ".join(hedges),
                "text": s[:120],
            })
        for q in find_empty_qualifiers(s):
            report["flags"].append({
                "sentence": i, "type": "empty_qualifier",
                "detail": f"empty qualifier: {q}", "text": s[:120],
            })
        for d in find_disclaimers(s):
            report["flags"].append({
                "sentence": i, "type": "disclaimer_chain",
                "detail": d, "text": s[:120],
            })
        if record is not None and any(m in s for m in LIMITATION_MARKERS):
            terms = [t for t in LIMITATION_TERMS if t in s]
            ungrounded = [t for t in terms if t not in record]
            if ungrounded:
                report["flags"].append({
                    "sentence": i, "type": "ungrounded_limitation",
                    "detail": "limitation terms absent from record: "
                              + ", ".join(ungrounded),
                    "text": s[:120],
                })

    report["flag_count"] = len(report["flags"])

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(f"sentences scanned: {report['sentences']}")
        print("per-sentence hedge counts: "
              + ", ".join(f"S{p['sentence']}={p['hedge_count']}"
                          for p in report["per_sentence_hedges"]))
        if report["flags"]:
            print(f"FLAGS: {report['flag_count']}")
            for fl in report["flags"]:
                print(f"  [S{fl['sentence']}] {fl['type']}: {fl['detail']}")
                print(f"      {fl['text']}")
        else:
            print("FLAGS: 0 (clean)")

    return 1 if report["flags"] else 0


if __name__ == "__main__":
    sys.exit(main())
