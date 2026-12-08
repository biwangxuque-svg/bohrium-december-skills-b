#!/usr/bin/env python3
"""Mechanical fidelity check: compare load-bearing tokens between an
original passage and its rewrite (Chinese + English).

This is an AUXILIARY net for mechanical errors. It flags things a
human/AI reviewer must then judge; a clean run does NOT certify
semantic fidelity, and flags are prompts, not verdicts.

Usage:
  check_fidelity.py <original.txt> <rewrite.txt>
      [--glossary terms.txt] [--targets E01,E02,...,E08]

Checks:
- numeric tokens (with units/percent/ranges) present in one text
  but not the other;
- negation markers lost or added (zh: 未/不/无/非/没有/未观察到…;
  en: not/no/never/without/no significant…);
- modality/status class changes (planned→completed, may→must,
  拟→已, 待冻结→已确定 …) via marker-class comparison;
- glossary terms dropped or introduced (optional);
- target completeness: every label in --targets must appear in
  the rewrite (optional).

Exit code: 0 = no flags; 1 = flags found (printed with locations).
"""

import argparse
import re
import sys

NUM_RE = re.compile(
    r"\d+(?:\.\d+)?\s*(?:%|‰|°C|℃|mm|cm|m|km|kg|g|mg|"
    r"s|min|h|Hz|kHz|MHz|MPa|kPa|Pa|N|W|kW|MW|V|A|"
    r"年|月|日|个|次|轮|组|例|株|m²|m³)?"
    r"(?:\s*[-–—~～]\s*\d+(?:\.\d+)?\s*(?:%|‰|°C|℃|mm|cm|m|km|kg|g|mg|s|min|h|Hz|kHz|MHz|MPa|kPa|Pa|N|W|kW|MW|V|A|年|月|日|个|次|轮|组|例|株|m²|m³)?)?"
)

NEG_ZH = ["未观察到", "未发现", "未检测到", "没有", "未", "无", "非", "不", "未达", "不存在"]
NEG_EN = ["no significant", "not observed", "not detected", "not", "no ", "never", "without", "none", "neither", "nor "]

# modality classes: (class name, zh markers, en markers)
MODALITY = [
    ("planned", ["拟", "计划", "拟验证", "待验证", "待冻结", "待定", "尚未", "未开展"],
     ["planned", "proposed", "to be verified", "pending", "not yet", "will be"]),
    ("completed", ["已完成", "已验证", "已确定", "已冻结", "结果表明", "已开展"],
     ["verified", "completed", "confirmed", "frozen", "results show", "was conducted"]),
    ("tentative", ["可能", "或许", "倾向于", "提示"],
     ["may", "might", "suggests", "suggesting", "tends to"]),
    ("strong", ["必须", "须", "证明", "证实", "导致"],
     ["must", "proves", "demonstrates", "causes", "caused"]),
    ("example", ["构造示例", "示例", "例如构造"],
     ["constructed example", "illustrative example"]),
    ("observed", ["观察到", "观测", "记录到"],
     ["observed", "recorded", "measured"]),
]


def numbers(text):
    return [re.sub(r"\s+", "", m.group(0)) for m in NUM_RE.finditer(text) if m.group(0).strip()]


def count_markers(text, markers):
    low = text.lower()
    out = {}
    for m in markers:
        mm = m.lower()
        if mm.isascii() and mm.replace(" ", "").isalpha():
            n = len(re.findall(r"\b" + re.escape(mm.strip()) + r"\b", low))
        else:
            n = low.count(mm)
        if n > 0:
            out[m] = n
    return out


def modality_classes(text):
    low = text.lower()
    present = {}
    for name, zh, en in MODALITY:
        hits = [m for m in zh + en if m.lower() in low]
        if hits:
            present[name] = hits
    return present


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("original")
    ap.add_argument("rewrite")
    ap.add_argument("--glossary")
    ap.add_argument("--targets")
    args = ap.parse_args()

    orig = open(args.original, encoding="utf-8").read()
    rew = open(args.rewrite, encoding="utf-8").read()
    flags = []

    # numbers
    on, rn = numbers(orig), numbers(rew)
    from collections import Counter
    oc, rc = Counter(on), Counter(rn)
    for tok in sorted(set(oc) | set(rc)):
        if oc[tok] != rc[tok]:
            flags.append(f"NUMBER {tok!r}: original x{oc[tok]} vs rewrite x{rc[tok]}")

    # negations
    for label, markers in (("zh", NEG_ZH), ("en", NEG_EN)):
        o = count_markers(orig, markers)
        r = count_markers(rew, markers)
        for m in sorted(set(o) | set(r)):
            if o.get(m, 0) != r.get(m, 0):
                flags.append(f"NEGATION[{label}] {m!r}: original x{o.get(m,0)} vs rewrite x{r.get(m,0)}")

    # modality classes
    om, rm = modality_classes(orig), modality_classes(rew)
    for cls in sorted(set(om) | set(rm)):
        if cls in om and cls not in rm:
            flags.append(f"MODALITY class {cls!r} present in original ({om[cls]}) but absent in rewrite")
        if cls in rm and cls not in om:
            flags.append(f"MODALITY class {cls!r} introduced in rewrite ({rm[cls]}) but absent in original")

    # glossary
    if args.glossary:
        terms = [t.strip() for t in open(args.glossary, encoding="utf-8") if t.strip()]
        for t in terms:
            if t in orig and t not in rew:
                flags.append(f"GLOSSARY term dropped: {t!r}")
            if t in rew and t not in orig:
                flags.append(f"GLOSSARY term introduced: {t!r}")

    # target completeness
    if args.targets:
        for t in [x.strip() for x in args.targets.split(",") if x.strip()]:
            if t not in rew:
                flags.append(f"TARGET missing in rewrite: {t}")

    if flags:
        print(f"FLAGS ({len(flags)}):")
        for f in flags:
            print(" -", f)
        print("Note: flags are prompts for the inventory diff, not verdicts.")
        return 1
    print("OK: no mechanical flags (numbers, negations, modality classes"
          + (", glossary" if args.glossary else "")
          + (", targets" if args.targets else "")
          + "). Semantic fidelity still requires the inventory diff.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
