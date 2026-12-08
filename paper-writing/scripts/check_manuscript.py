#!/usr/bin/env python3
"""Consistency checker for evidence-grounded manuscript drafts (v2).

Checks a Markdown manuscript draft against a materials manifest JSON
(and, when supplied, a claim ledger JSON):

  * numeric consistency  - each manifest quantity is reported with the
    same value everywhere it appears (abstract = results = tables);
    per-section values are reported side by side
  * derived numbers      - manifest `derived` entries are recomputed
    from their formula and inputs; the draft's reported derived
    values must match the recomputation within tolerance
  * untraceable numbers  - numeric tokens matching no manifest
    quantity (percent/proportion dual forms honoured when declared)
  * citation resolution  - bracket keys, author-year citations
    (English and Chinese), and numbered citations (when declared)
    resolve to the manifest reference list; every listed reference
    is cited; the draft's reference-list entries match the manifest
    on year and DOI; phantom entries are errors
  * terminology          - non-canonical glossary variants flagged;
    abbreviations defined at first use; unregistered abbreviations
    inventoried
  * claim audit          - every ledger claim is written in its
    section with its anchors present; causal-strength claims are
    gated on the declared study design; discussion/conclusion
    claims anchor back to results; research questions are stated
    in the introduction and answered in the conclusion; factual
    sentences with no anchor are listed explicitly
  * language calibration - causal verbs under a non-causal design,
    "no effect" absence claims without an equivalence margin,
    significance language without (or against) a p-value, hedge
    stacking, duplicate sentences, over-long sentences, vague
    sentence openers
  * captions             - figure/table captions exist, their
    numbers trace to the manifest and to the figure's supported
    quantities, caption causal language is gated like body text
  * conflicts            - conflicted quantities must be surfaced
    in the draft, not silently resolved
  * placeholders         - [AUTHOR: ...], [PENDING: ...], TODO,
    TBD, XX inventoried
  * structure            - required sections present and in order;
    abstract carries quantities and a conclusion; declaration
    fields present; per-section and total word limits

Usage:
    python3 check_manuscript.py DRAFT.md MANIFEST.json
        [--claims CLAIMS.json] [--out report.json] [--md report.md]

Exit codes: 0 = no errors, 1 = errors found, 2 = bad input.
Standard library only. Deterministic output.
"""

import argparse
import ast
import json
import re
import sys

NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+")
YEAR_RE = re.compile(r"^(19|20)\d\d$")
CITATION_RE = re.compile(r"\[@?([A-Za-z][\w:.-]*)\]")
NUMBERED_CITATION_RE = re.compile(r"\[(\d+(?:\s*[-,]\s*\d+)*)\]")
PLACEHOLDER_RES = [
    re.compile(r"\[AUTHOR:[^\]]*\]"),
    re.compile(r"\[PENDING:[^\]]*\]"),
    re.compile(r"\bTODO\b"),
    re.compile(r"\bTBD\b"),
    re.compile(r"\bXX+\b"),
    re.compile(r"\?\?"),
]
FIGURE_MENTION_RE = re.compile(r"(Figure|Fig\.|Table|图|表)\s*(\d+)\b")
CAPTION_RE = re.compile(
    r"^\s*(?:\*\*)?\s*(Figure|Fig\.|Table|图|表)\s*(\d+)\s*(?:\*\*)?\s*[:.：、．]"
)
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\]\)]+")
P_VALUE_RE = re.compile(r"\bp\s*[=<≤]\s*(\d*\.\d+)")
SIGNIFICANT_RE = re.compile(r"\bsignificant(ly)?\b|显著", re.IGNORECASE)
NEGATED_SIGNIFICANT_RE = re.compile(
    r"not\s+significant|non-?significant|no\s+significant|insignificant"
    r"|不显著|无显著|未达显著",
    re.IGNORECASE,
)
CAUSAL_RES = [
    re.compile(
        r"\b(caus\w+|lead to|leads to|led to|result in|results in|"
        r"resulted in|improv\w+|reduc\w+|increas\w+|decreas\w+|"
        r"enhanc\w+|prevent\w+|boost\w+|driv\w+|give rise to|"
        r"responsible for)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bprov(?:e|es|ed|en)\b", re.IGNORECASE),
    re.compile(r"导致|引起|提高|降低|改善|促进|抑制|证明|证实|增强|减弱"),
]
ABSENCE_RES = [
    re.compile(
        r"\b(no effect|no difference|no impact|does not affect|"
        r"did not affect|has no effect|had no effect)\b",
        re.IGNORECASE,
    ),
    re.compile(r"无效|没有差异|无差异|没有影响|无影响|不起作用"),
]
HEDGE_RES = [
    re.compile(
        r"\b(may|might|could|possibly|perhaps|potentially|presumably|"
        r"suggest\w*|appear\w*|seem\w*|likely|probably|tend\w*)\b",
        re.IGNORECASE,
    ),
    re.compile(r"可能|也许|或许|似乎|倾向于|有望|大概|估计"),
]
SUPERLATIVE_RE = re.compile(
    r"\b(first|novel|best|highest|largest|unprecedented|state-of-the-art)\b"
    r"|首次|最优|最高|最大|首创",
    re.IGNORECASE,
)
REPORTING_RE = re.compile(
    r"\b(show\w*|indicat\w*|demonstrat\w*|suggest\w*|reveal\w*)\b"
    r"|表明|显示|证实|提示",
    re.IGNORECASE,
)
VAGUE_OPENER_RE = re.compile(
    r"^(This|It|These|Those)\s+(is|was|are|were|shows|showed|indicates|"
    r"indicated|suggests|suggested|means|implies|implied)\b"
    r"|^[这该其它](是|表明|说明|意味着|显示)"
)
CONFLICT_MARKER_RE = re.compile(
    r"conflict|disagree|discrepan|不一致|冲突|矛盾|分歧", re.IGNORECASE
)
CONCLUSION_MARKER_RE = re.compile(
    r"conclud|indicat|suggest|show|demonstrat|表明|结论|提示|显示|证实",
    re.IGNORECASE,
)
ABBREV_TOKEN_RE = re.compile(r"\b[A-Z]{3,}\b")
SENTENCE_PROTECT = [
    "et al.", "e.g.", "i.e.", "Fig.", "Figs.", "Dr.", "Mr.", "Mrs.",
    "vs.", "approx.", "U.S.", "U.K.", "No.",
]
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
EN_WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


def norm_number(tok):
    try:
        return float(tok.replace(",", ""))
    except ValueError:
        return None


def numbers_equal(a, b, tol=1e-9):
    return a is not None and b is not None and abs(a - b) <= tol


class Finding:
    def __init__(self, severity, ftype, message, section=None, line=None):
        self.severity = severity  # "error" | "warning" | "info"
        self.type = ftype
        self.message = message
        self.section = section
        self.line = line

    def to_dict(self):
        return {
            "severity": self.severity,
            "type": self.type,
            "message": self.message,
            "section": self.section,
            "line": self.line,
        }


# ---------------------------------------------------------------- text utils

def split_sections(lines):
    sections = []
    current_name = "(preamble)"
    current = []
    for i, raw in enumerate(lines, start=1):
        m = re.match(r"^#{1,6}\s+(.*)$", raw)
        if m:
            sections.append((current_name, current))
            current_name = m.group(1).strip()
            current = [(i, raw)]
        else:
            current.append((i, raw))
    sections.append((current_name, current))
    return [(n, ls) for n, ls in sections if ls]


def is_references_section(name):
    low = name.lower()
    return "reference" in low or "bibliography" in low or "参考文献" in name


def is_abstract_section(name):
    return "abstract" in name.lower() or "摘要" in name


def section_matches(required, section_names):
    if isinstance(required, dict):
        names = [required.get("name", "")] + required.get("aliases", [])
    else:
        names = [required]
    for sn in section_names:
        low = sn.lower()
        for n in names:
            if n and (n.lower() in low or n in sn):
                return True
    return False


def find_section(required, section_names):
    """Return the draft section name matching `required`, or None."""
    if isinstance(required, dict):
        names = [required.get("name", "")] + required.get("aliases", [])
    else:
        names = [required]
    for sn in section_names:
        low = sn.lower()
        for n in names:
            if n and (n.lower() in low or n in sn):
                return sn
    return None


def split_sentences(text):
    protected = text
    for ab in SENTENCE_PROTECT:
        protected = protected.replace(ab, ab.replace(".", "\u0001"))
    parts = re.split(r"(?<=[.!?])\s+|(?<=[。！？])|(?<=[.!?])(?=[\u4e00-\u9fff])", protected)
    out = []
    for p in parts:
        s = p.replace("\u0001", ".").strip()
        if s:
            out.append(s)
    return out


def iter_sentences(lines_with_section):
    """Yield (sentence, section, lineno) skipping headings, tables,
    reference lists and caption lines."""
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        stripped = text.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("|"):
            continue
        if CAPTION_RE.match(text):
            continue
        for sent in split_sentences(text):
            yield sent, section, lineno


def count_words(text):
    return len(EN_WORD_RE.findall(text)) + len(CJK_RE.findall(text))


# ---------------------------------------------------------------- derived

def eval_formula(formula, values):
    tree = ast.parse(formula, mode="eval")

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in values:
                return float(values[node.id])
            raise KeyError(f"unknown quantity id '{node.id}'")
        if isinstance(node, ast.BinOp):
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Pow):
                return left ** right
            if isinstance(node.op, ast.Mod):
                return left % right
            raise ValueError("operator not allowed in derived formula")
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id == "abs"
            and len(node.args) == 1
        ):
            return abs(ev(node.args[0]))
        raise ValueError("expression not allowed in derived formula")

    return ev(tree)


def compute_derived(manifest, findings):
    """Return (derived_checks, derived_values) with recomputation."""
    values = {}
    for q in manifest.get("quantities", []):
        if isinstance(q.get("value"), (int, float)):
            values[q.get("id")] = float(q["value"])
    checks = []
    derived_values = {}
    pending = list(manifest.get("derived", []))
    for _ in range(10):
        if not pending:
            break
        progressed = False
        still = []
        for d in pending:
            did = d.get("id", "?")
            formula = d.get("formula", "")
            declared = d.get("value")
            tol = d.get("tolerance")
            if not isinstance(tol, (int, float)):
                base = abs(declared) if isinstance(declared, (int, float)) else 1.0
                tol = max(0.05, 0.005 * base)
            try:
                recomputed = eval_formula(formula, values)
            except KeyError:
                still.append(d)
                continue
            except Exception as exc:  # formula error is a finding, not a crash
                findings.append(
                    Finding(
                        "error",
                        "derived_error",
                        f"Derived quantity '{did}' formula '{formula}' "
                        f"cannot be evaluated: {exc}",
                    )
                )
                checks.append(
                    {"id": did, "declared": declared, "recomputed": None,
                     "tolerance": tol, "ok": False}
                )
                progressed = True
                continue
            ok = isinstance(declared, (int, float)) and numbers_equal(
                recomputed, float(declared), tol
            )
            if not ok:
                findings.append(
                    Finding(
                        "error",
                        "derived_mismatch",
                        f"Derived quantity '{did}' declared as {declared} "
                        f"but formula '{formula}' recomputes to "
                        f"{recomputed:.6g} (tolerance {tol:g})",
                    )
                )
            checks.append(
                {"id": did, "declared": declared,
                 "recomputed": recomputed, "tolerance": tol, "ok": ok}
            )
            values[did] = recomputed
            derived_values[did] = (recomputed, tol)
            progressed = True
        pending = still
        if not progressed:
            break
    for d in pending:
        did = d.get("id", "?")
        findings.append(
            Finding(
                "error",
                "derived_error",
                f"Derived quantity '{did}' formula '{d.get('formula', '')}' "
                f"references unknown or cyclic quantity ids",
            )
        )
        checks.append(
            {"id": did, "declared": d.get("value"), "recomputed": None,
             "tolerance": None, "ok": False}
        )
    return checks, derived_values


# ---------------------------------------------------------------- quantities

def accepted_values(quantity, derived_values):
    """List of (value, form_name, tolerance) accepted for a quantity."""
    out = []
    qid = quantity.get("id")
    if qid in derived_values:
        val, tol = derived_values[qid]
        out.append((val, "derived", tol))
        return out
    base = quantity.get("value")
    if isinstance(base, (int, float)):
        out.append((float(base), "canonical", 1e-9))
        forms = quantity.get("forms", [])
        unit = str(quantity.get("unit", ""))
        if "proportion" in forms and unit == "%":
            out.append((float(base) / 100.0, "proportion", 1e-9))
        if "percent" in forms and unit in ("", "proportion", "fraction", "ratio"):
            out.append((float(base) * 100.0, "percent", 1e-9))
    for v in quantity.get("alt_values", []):
        if isinstance(v, (int, float)):
            out.append((float(v), "alt", 1e-9))
    return out


def effective_quantities(manifest):
    qs = list(manifest.get("quantities", []))
    for d in manifest.get("derived", []):
        qs.append(
            {
                "id": d.get("id"),
                "label": d.get("label", d.get("id", "")),
                "aliases": d.get("aliases", []),
                "pattern": d.get("pattern"),
                "value": d.get("value"),
                "unit": d.get("unit", ""),
                "derived": True,
            }
        )
    return qs


def find_quantity_occurrences(lines_with_section, quantity):
    """Yield (value, section, lineno, matched_text, bridge_len).

    bridge_len is the character distance from the start of the
    quantity's anchor phrase to the captured number; when two
    patterns capture the same number on one line, the shorter
    bridge owns the number.
    """
    pattern = quantity.get("pattern")
    if pattern:
        try:
            rx = re.compile(pattern, re.IGNORECASE)
        except re.error:
            return
        for lineno, text, section in lines_with_section:
            for m in rx.finditer(text):
                val = norm_number(m.group(1))
                if val is not None:
                    yield val, section, lineno, m.group(0), m.start(1) - m.start(0)
        return
    aliases = [quantity.get("label", "")] + quantity.get("aliases", [])
    aliases = [a for a in aliases if a]
    for lineno, text, section in lines_with_section:
        low = text.lower()
        hit_aliases = [a for a in aliases if a.lower() in low]
        if not hit_aliases:
            continue
        for m in NUMBER_RE.finditer(text):
            val = norm_number(m.group(0))
            if val is None:
                continue
            if re.search(r"(图|表|Figure|Fig\.?|Table)\s*$",
                         text[max(0, m.start() - 12):m.start()]):
                continue  # figure/table identifier, not a quantity value
            bridge = 10 ** 9
            for a in hit_aliases:
                pos = low.find(a.lower())
                if pos >= 0 and pos + len(a) <= m.start():
                    bridge = min(bridge, m.start() - (pos + len(a)))
            yield val, section, lineno, m.group(0), bridge


def anchor_phrases(quantity):
    """Phrases that identify a quantity in text: label, aliases, and
    the literal word sequences inside its regex pattern."""
    phrases = [quantity.get("label", "")] + list(quantity.get("aliases", []))
    pattern = quantity.get("pattern") or ""
    phrases.extend(p.strip() for p in re.findall(r"[A-Za-z][A-Za-z ]{2,}", pattern))
    phrases.extend(re.findall(r"[\u4e00-\u9fff]{2,}", pattern))
    return [p.lower() for p in phrases if p and len(p.strip()) >= 3]


def check_quantities(lines_with_section, manifest, derived_values, findings):
    quantities = effective_quantities(manifest)
    all_accepted = []
    for q in quantities:
        all_accepted.extend(accepted_values(q, derived_values))
    phrases_by_qid = {q.get("id"): anchor_phrases(q) for q in quantities}
    line_text = {lineno: text for lineno, text, _s in lines_with_section}
    occurrences_by_qid = {
        q.get("id"): list(find_quantity_occurrences(lines_with_section, q))
        for q in quantities
    }
    quantity_sections = {}
    for q in quantities:
        qid = q.get("id", q.get("label", "?"))
        accepted = accepted_values(q, derived_values)
        occurrences = occurrences_by_qid[qid]
        per_section = {}
        forms_used = set()
        for val, section, lineno, matched, bridge in occurrences:
            hit = None
            for acc_val, form, tol in accepted:
                if numbers_equal(val, acc_val, tol):
                    hit = form
                    break
            if hit is None:
                # Cross-quantity guard: a loose pattern bridge may
                # capture another quantity's number ("degradation
                # efficiency by a relative improvement of 48.2",
                # "Degradation efficiency across 120 independent
                # runs"). When two patterns capture the same value
                # on one line, the shorter anchor-to-number bridge
                # owns the number; the longer bridge is skipped.
                # Fallback: the value is accepted by another
                # quantity whose anchor phrase is on the line.
                line_low = line_text.get(lineno, matched).lower()
                belongs_elsewhere = False
                for q2 in quantities:
                    if q2.get("id") == qid:
                        continue
                    closer_capture = bool(q2.get("pattern")) and any(
                        numbers_equal(val, v2, 1e-9)
                        and l2 == lineno
                        and b2 < bridge
                        for v2, _s2, l2, _m2, b2 in occurrences_by_qid[q2.get("id")]
                    )
                    accepted_elsewhere = any(
                        numbers_equal(val, av, atol)
                        for av, _f, atol in accepted_values(q2, derived_values)
                    ) and any(
                        p in line_low
                        for p in phrases_by_qid.get(q2.get("id"), [])
                    )
                    if closer_capture or accepted_elsewhere:
                        belongs_elsewhere = True
                        break
                if belongs_elsewhere:
                    continue
                if not q.get("pattern") and any(
                    numbers_equal(val, av, atol) for av, _, atol in all_accepted
                ):
                    continue
            per_section.setdefault(section, [])
            if val not in per_section[section]:
                per_section[section].append(val)
            if hit is not None:
                forms_used.add(hit)
                continue
            findings.append(
                Finding(
                    "error",
                    "numeric_mismatch",
                    f"Quantity '{qid}' reported as {val} but manifest "
                    f"value is {accepted[0][0] if accepted else '?'} "
                    f"(matched: '{matched.strip()}')",
                    section,
                    lineno,
                )
            )
        quantity_sections[qid] = {
            sec: sorted(vals) for sec, vals in sorted(per_section.items())
        }
        if len(forms_used) > 1:
            findings.append(
                Finding(
                    "info",
                    "mixed_numeric_forms",
                    f"Quantity '{qid}' is reported in multiple numeric "
                    f"forms ({', '.join(sorted(forms_used))}); values "
                    f"agree but one form throughout reads cleaner",
                )
            )
        if not occurrences:
            findings.append(
                Finding(
                    "warning",
                    "quantity_not_reported",
                    f"Quantity '{qid}' (manifest value "
                    f"{accepted[0][0] if accepted else '?'}) never appears "
                    f"in the draft",
                )
            )
        # Conflict surfacing: both values + an explicit marker.
        if q.get("conflicted"):
            seen = {v for vals in per_section.values() for v in vals}
            acc_vals = [av for av, _, _ in accepted]
            # An alt value also counts as surfaced when it appears
            # on a line carrying a conflict marker or one of this
            # quantity's anchor phrases ("the records disagree:
            # 87.3% vs 85.1%"), even if the quantity pattern did
            # not capture it.
            phrases = phrases_by_qid.get(qid, [])
            for _l, text, _s in lines_with_section:
                low = text.lower()
                if not (CONFLICT_MARKER_RE.search(text)
                        or any(p in low for p in phrases)):
                    continue
                for mnum in NUMBER_RE.finditer(text):
                    v = norm_number(mnum.group(0))
                    if v is not None:
                        seen.add(v)
            distinct_seen = [
                av for av in acc_vals
                if any(numbers_equal(sv, av, 1e-9) for sv in seen)
            ]
            draft_text = "\n".join(t for _, t, _ in lines_with_section)
            marker = bool(CONFLICT_MARKER_RE.search(draft_text)) or (
                "[AUTHOR:" in draft_text
                and (str(qid) in draft_text or str(q.get("label", "")) in draft_text)
            )
            if len(distinct_seen) < 2 or not marker:
                findings.append(
                    Finding(
                        "error",
                        "conflict_not_surfaced",
                        f"Quantity '{qid}' is conflicted in the materials "
                        f"(values {acc_vals}) but the draft does not "
                        f"surface the conflict with both values and an "
                        f"explicit note",
                    )
                )
    return quantity_sections


def allowed_number_list(manifest, derived_values):
    allowed = []
    for q in effective_quantities(manifest):
        allowed.extend(accepted_values(q, derived_values))
    for v in manifest.get("allowed_numbers", []):
        if isinstance(v, (int, float)):
            allowed.append((float(v), "allowed", 1e-9))
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        m = re.search(r"(\d+)", str(item.get("id", "")))
        if m:
            allowed.append((float(m.group(1)), "figure_table_number", 1e-9))
    return allowed


def check_untraceable_numbers(lines_with_section, manifest, derived_values, findings):
    allowed = allowed_number_list(manifest, derived_values)
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        if text.lstrip().startswith("#"):
            continue
        cleaned = CITATION_RE.sub(" ", text)
        cleaned = FIGURE_MENTION_RE.sub(" ", cleaned)
        cleaned = re.sub(r"\[AUTHOR:[^\]]*\]", " ", cleaned)
        cleaned = re.sub(r"\[PENDING:[^\]]*\]", " ", cleaned)
        for m in NUMBER_RE.finditer(cleaned):
            tok = m.group(0)
            if YEAR_RE.match(tok):
                continue
            val = norm_number(tok)
            if val is None:
                continue
            if any(numbers_equal(val, av, atol) for av, _, atol in allowed):
                continue
            findings.append(
                Finding(
                    "warning",
                    "untraceable_number",
                    f"Number {tok} matches no manifest quantity; "
                    f"verify it comes from the materials or add it to "
                    f"the manifest with its source",
                    section,
                    lineno,
                )
            )


# ---------------------------------------------------------------- citations

def ref_surname(ref):
    authors = str(ref.get("authors", "")).strip()
    if not authors:
        return ""
    first = authors.split(",")[0].strip()
    return first.split()[0] if first else ""


def extract_citations(lines_with_section, manifest):
    """Return {key: [(section, lineno), ...]} covering bracket keys,
    author-year citations, and numbered citations when declared."""
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    cited = {}
    style = str(manifest.get("citation_style", "")).lower()

    def add(key, section, lineno):
        if key:
            cited.setdefault(key, []).append((section, lineno))

    # Author-year index: (surname_lower, year) -> key; ZH name substring.
    ay_index = {}
    for key, ref in refs.items():
        surname = ref_surname(ref)
        year = ref.get("year")
        if surname and year:
            ay_index[(surname.lower(), int(year))] = key

    unresolved_ay = []
    ref_list = list(manifest.get("references", []))

    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        for m in CITATION_RE.finditer(text):
            if m.end() < len(text) and text[m.end()] == "(":
                continue
            add(m.group(1), section, lineno)
        if style == "numbered":
            for m in NUMBERED_CITATION_RE.finditer(text):
                for part in re.split(r"\s*,\s*", m.group(1)):
                    if "-" in part:
                        lo, hi = part.split("-", 1)
                        nums = range(int(lo), int(hi) + 1)
                    else:
                        nums = [int(part)]
                    for n in nums:
                        if 1 <= n <= len(ref_list):
                            add(ref_list[n - 1].get("key"), section, lineno)
                        else:
                            unresolved_ay.append(
                                (f"[{n}]", section, lineno)
                            )
        # Narrative author-year: Surname et al. (YYYY) / Surname (YYYY)
        for m in re.finditer(
            r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?\s*\((\d{4})\)", text
        ):
            key = ay_index.get((m.group(1).lower(), int(m.group(2))))
            if key:
                add(key, section, lineno)
            else:
                unresolved_ay.append((m.group(0), section, lineno))
        for m in re.finditer(
            r"([A-Z][A-Za-z'’-]+)\s+(?:&|and)\s+([A-Z][A-Za-z'’-]+)\s*\((\d{4})\)",
            text,
        ):
            key = ay_index.get((m.group(1).lower(), int(m.group(3))))
            if key:
                add(key, section, lineno)
            else:
                unresolved_ay.append((m.group(0), section, lineno))
        # Parenthetical author-year: (Surname, YYYY) / (Surname et al., YYYY; ...)
        for pm in re.finditer(r"\(([^()]*\d{4}[^()]*)\)", text):
            inner = pm.group(1)
            for m in re.finditer(
                r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?,\s*(\d{4})", inner
            ):
                key = ay_index.get((m.group(1).lower(), int(m.group(2))))
                if key:
                    add(key, section, lineno)
                else:
                    unresolved_ay.append((m.group(0), section, lineno))
        # Chinese author-year: 姓名（YYYY）/ 姓名等（YYYY）
        for m in re.finditer(r"([\u4e00-\u9fff]{2,4})(?:等)?\s*[（(](\d{4})[)）]", text):
            name, year = m.group(1), int(m.group(2))
            hit = None
            for key, ref in refs.items():
                if name in str(ref.get("authors", "")) and int(ref.get("year") or 0) == year:
                    hit = key
                    break
            if hit:
                add(hit, section, lineno)
            else:
                unresolved_ay.append((m.group(0), section, lineno))
    return cited, unresolved_ay


def extract_reference_entries(lines_with_section, manifest):
    """Return {key: (lineno, entry_text)} for entries in the draft's
    reference list, recognizing bracket-key, author-year, and
    numbered entry styles."""
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    ref_list = list(manifest.get("references", []))
    style = str(manifest.get("citation_style", "")).lower()
    entries = {}
    phantom = []
    for lineno, text, section in lines_with_section:
        if not is_references_section(section):
            continue
        stripped = text.strip()
        if not stripped or stripped.startswith("#"):
            continue
        key_hit = None
        for m in CITATION_RE.finditer(text):
            key_hit = m.group(1)
            break
        if key_hit:
            if key_hit in refs:
                entries[key_hit] = (lineno, text)
            else:
                phantom.append((key_hit, lineno, text))
            continue
        if style == "numbered":
            m = re.match(r"^\s*[-*]?\s*\[?(\d+)\]?[.)]\s", text)
            if m:
                n = int(m.group(1))
                if 1 <= n <= len(ref_list):
                    entries[ref_list[n - 1].get("key")] = (lineno, text)
                else:
                    phantom.append((f"[{n}]", lineno, text))
                continue
        # Author-year entry: surname + year on the line.
        for key, ref in refs.items():
            surname = ref_surname(ref)
            year = ref.get("year")
            if surname and year and surname in text and str(year) in text:
                entries.setdefault(key, (lineno, text))
                break
    return entries, phantom


def check_citations(lines_with_section, manifest, findings):
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    cited, unresolved_ay = extract_citations(lines_with_section, manifest)
    entries, phantom = extract_reference_entries(lines_with_section, manifest)

    for key, places in sorted(cited.items()):
        if key not in refs:
            section, lineno = places[0]
            findings.append(
                Finding(
                    "error",
                    "unresolved_citation",
                    f"Citation [{key}] is not in the manifest "
                    f"reference list (phantom or reconstructed "
                    f"reference)",
                    section,
                    lineno,
                )
            )
        elif key not in entries:
            findings.append(
                Finding(
                    "error",
                    "citation_missing_from_list",
                    f"Citation [{key}] is cited but absent from the "
                    f"draft's reference list",
                    places[0][0],
                    places[0][1],
                )
            )
        if len(places) > 8:
            findings.append(
                Finding(
                    "info",
                    "possible_overcitation",
                    f"Reference [{key}] is cited {len(places)} times; "
                    f"check each citation supports its sentence "
                    f"(over-citation / decorative citation risk)",
                )
            )

    seen_ay = set()
    for label, section, lineno in unresolved_ay:
        sig = (label, section, lineno)
        if sig in seen_ay:
            continue
        seen_ay.add(sig)
        findings.append(
            Finding(
                "error",
                "unresolved_author_year_citation",
                f"Citation '{label}' does not match any reference in "
                f"the manifest (surname + year not found)",
                section,
                lineno,
            )
        )

    for key, lineno, _text in phantom:
        findings.append(
            Finding(
                "error",
                "phantom_reference_entry",
                f"Reference list entry [{key}] is not in the "
                f"manifest reference list",
                "References",
                lineno,
            )
        )

    # Reference-entry detail checks: year, DOI, title.
    for key, (lineno, entry_text) in sorted(entries.items()):
        ref = refs.get(key, {})
        year = ref.get("year")
        if year:
            # Strip DOIs first: a DOI like example.chen2021 must not
            # masquerade as the entry's year.
            cleaned = DOI_RE.sub(" ", entry_text)
            ym = re.search(r"\((\d{4})\)", cleaned) or re.search(
                r"\b(\d{4})\b", cleaned
            )
            if ym is None:
                findings.append(
                    Finding(
                        "error",
                        "reference_detail_mismatch",
                        f"Reference list entry [{key}] does not show the "
                        f"manifest year {year}",
                        "References",
                        lineno,
                    )
                )
            elif int(ym.group(1)) != int(year):
                findings.append(
                    Finding(
                        "error",
                        "reference_detail_mismatch",
                        f"Reference list entry [{key}] shows year "
                        f"{ym.group(1)} but the manifest year is {year}",
                        "References",
                        lineno,
                    )
                )
        manifest_doi = str(ref.get("doi", "")).strip().lower().rstrip(".,;")
        entry_dois = [
            d.lower().rstrip(".,;") for d in DOI_RE.findall(entry_text)
        ]
        if manifest_doi:
            if entry_dois and manifest_doi not in entry_dois:
                findings.append(
                    Finding(
                        "error",
                        "reference_detail_mismatch",
                        f"Reference list entry [{key}] shows DOI "
                        f"{entry_dois[0]} but the manifest DOI is "
                        f"{manifest_doi}",
                        "References",
                        lineno,
                    )
                )
            elif not entry_dois:
                findings.append(
                    Finding(
                        "warning",
                        "reference_doi_missing_in_entry",
                        f"Reference list entry [{key}] omits the DOI "
                        f"present in the materials ({manifest_doi})",
                        "References",
                        lineno,
                    )
                )
        title = str(ref.get("title", "")).strip()
        if title:
            title_words = [w for w in re.split(r"\W+", title.lower()) if len(w) > 2]
            entry_low = entry_text.lower()
            hits = sum(1 for w in title_words[:6] if w in entry_low)
            if title_words and hits < max(1, len(title_words[:6]) // 2):
                findings.append(
                    Finding(
                        "warning",
                        "reference_title_mismatch",
                        f"Reference list entry [{key}] does not appear "
                        f"to carry the manifest title '{title}'",
                        "References",
                        lineno,
                    )
                )

    for key in sorted(refs):
        if key not in cited:
            findings.append(
                Finding(
                    "warning",
                    "uncited_reference",
                    f"Reference [{key}] is in the manifest but never "
                    f"cited in the draft",
                )
            )

    required_fields = manifest.get(
        "required_reference_fields", ["authors", "year", "title"]
    )
    for key, ref in sorted(refs.items()):
        missing = [f for f in required_fields if not ref.get(f)]
        if missing:
            findings.append(
                Finding(
                    "warning",
                    "reference_field_missing",
                    f"Reference [{key}] lacks field(s) "
                    f"{', '.join(missing)} in the provided materials; "
                    f"flag for the author, do not reconstruct",
                )
            )
        doi = str(ref.get("doi", "")).strip()
        if doi and not re.match(r"^10\.\d{4,9}/\S+$", doi):
            findings.append(
                Finding(
                    "warning",
                    "reference_doi_malformed",
                    f"Reference [{key}] DOI '{doi}' in the materials "
                    f"does not match the DOI pattern; verify it "
                    f"against the source",
                )
            )
    return cited, entries


# ---------------------------------------------------------------- terminology

def check_terminology(lines_with_section, manifest, findings):
    for entry in manifest.get("glossary", []):
        canonical = entry.get("canonical", "")
        for variant in entry.get("variants", []):
            rx = re.compile(
                r"(?<![\w-])" + re.escape(variant) + r"(?![\w-])",
                re.IGNORECASE,
            )
            for lineno, text, section in lines_with_section:
                if rx.search(text):
                    findings.append(
                        Finding(
                            "warning",
                            "term_variant",
                            f"Non-canonical term '{variant}' used; "
                            f"canonical form is '{canonical}'",
                            section,
                            lineno,
                        )
                    )
    # Abbreviations: defined at first use; unregistered inventoried.
    # Registered abbreviations are searched directly (they may be
    # shorter than the auto-detection token pattern, e.g. "MB").
    registry = {}
    for entry in manifest.get("abbreviations", []):
        if entry.get("abbr"):
            registry[entry["abbr"]] = entry.get("expansion", "")
    first_use = {}
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        cleaned = re.sub(r"\[AUTHOR:[^\]]*\]", " ", text)
        cleaned = re.sub(r"\[PENDING:[^\]]*\]", " ", cleaned)
        for m in ABBREV_TOKEN_RE.finditer(cleaned):
            tok = m.group(0)
            if tok not in first_use:
                first_use[tok] = (lineno, text, section)
    for abbr, expansion in sorted(registry.items()):
        if re.search(r"[A-Za-z]", abbr):
            abbr_rx = re.compile(r"(?<![A-Za-z])" + re.escape(abbr) + r"(?![A-Za-z])")
        else:
            abbr_rx = re.compile(re.escape(abbr))
        hit = None
        for lineno, text, section in lines_with_section:
            if is_references_section(section):
                continue
            if abbr_rx.search(text):
                hit = (lineno, text, section)
                break
        if hit is None:
            findings.append(
                Finding(
                    "info",
                    "abbreviation_unused",
                    f"Registered abbreviation '{abbr}' never appears "
                    f"in the draft",
                )
            )
            continue
        lineno, text, section = hit
        defined = False
        if expansion:
            patterns = [
                re.escape(expansion) + r"\s*[（(]\s*" + re.escape(abbr) + r"\s*[)）]",
                re.escape(abbr) + r"\s*[（(]\s*" + re.escape(expansion) + r"\s*[)）]",
            ]
            defined = any(
                re.search(p, text, re.IGNORECASE) for p in patterns
            )
        if not defined:
            findings.append(
                Finding(
                    "warning",
                    "abbreviation_not_defined",
                    f"Abbreviation '{abbr}' is first used without its "
                    f"expansion '{expansion}'",
                    section,
                    lineno,
                )
            )
    for tok, (lineno, _text, section) in sorted(first_use.items()):
        if tok not in registry:
            findings.append(
                Finding(
                    "info",
                    "unregistered_abbreviation",
                    f"Abbreviation-like token '{tok}' is used but not "
                    f"in the manifest abbreviation registry",
                    section,
                    lineno,
                )
            )


def check_placeholders(lines_with_section, findings):
    found = []
    for lineno, text, section in lines_with_section:
        for rx in PLACEHOLDER_RES:
            for m in rx.finditer(text):
                found.append((m.group(0), section, lineno))
                findings.append(
                    Finding(
                        "info",
                        "placeholder",
                        f"Placeholder '{m.group(0)}' awaits author input",
                        section,
                        lineno,
                    )
                )
    return found


# ---------------------------------------------------------------- language

def design_of(manifest):
    design = manifest.get("design") or {}
    return design


def causal_allowed(manifest):
    design = design_of(manifest)
    if not design:
        return None  # undeclared: gating skipped, warning emitted once
    return bool(design.get("causal_claims_allowed", False))


def causal_hits(sentence):
    if re.search(r"from\s+[\d.]", sentence) and re.search(r"to\s+[\d.]", sentence):
        return []  # descriptive from-to change report
    hits = []
    for rx in CAUSAL_RES:
        hits.extend(m.group(0) for m in rx.finditer(sentence))
    return hits


def check_language(lines_with_section, manifest, findings):
    allowed = causal_allowed(manifest)
    design = design_of(manifest)
    if allowed is None:
        findings.append(
            Finding(
                "warning",
                "design_not_declared",
                "Manifest declares no study design; causal-language "
                "gating is off. Declare design.type and "
                "design.causal_claims_allowed so claim strength can "
                "be checked against the design",
            )
        )
    # Sections containing a p-value occurrence (for significance gating).
    p_sections = set()
    for lineno, text, section in lines_with_section:
        if P_VALUE_RE.search(text):
            p_sections.add(section)
    has_equivalence = bool(design.get("equivalence_margin"))

    seen_sentences = {}
    for sent, section, lineno in iter_sentences(lines_with_section):
        low = sent.lower()
        # Causal language gating.
        if allowed is False:
            hits = causal_hits(sent)
            if hits:
                findings.append(
                    Finding(
                        "warning",
                        "causal_language",
                        f"Causal/effect wording ({', '.join(sorted(set(hits))[:3])}) "
                        f"under a design that does not earn causal "
                        f"claims; rephrase associationally or justify "
                        f"from the design: \"{sent[:120]}\"",
                        section,
                        lineno,
                    )
                )
        # Absence overclaim.
        if not has_equivalence and any(rx.search(sent) for rx in ABSENCE_RES):
            findings.append(
                Finding(
                    "warning",
                    "absence_overclaim",
                    f"Absence claim without a declared equivalence "
                    f"margin; non-significance is not evidence of no "
                    f"effect: \"{sent[:120]}\"",
                    section,
                    lineno,
                )
            )
        # Significance language.
        if SIGNIFICANT_RE.search(sent):
            pm = P_VALUE_RE.search(sent)
            if pm and float(pm.group(1)) >= 0.05 and not NEGATED_SIGNIFICANT_RE.search(sent):
                findings.append(
                    Finding(
                        "error",
                        "significance_misreported",
                        f"Sentence claims significance with p = "
                        f"{pm.group(1)} (>= 0.05): \"{sent[:120]}\"",
                        section,
                        lineno,
                    )
                )
            elif section not in p_sections:
                findings.append(
                    Finding(
                        "warning",
                        "significance_without_p",
                        f"Significance language in a section reporting "
                        f"no p-value: \"{sent[:120]}\"",
                        section,
                        lineno,
                    )
                )
        # Hedge stacking.
        hedge_count = 0
        for rx in HEDGE_RES:
            hedge_count += len({m.group(0).lower() for m in rx.finditer(sent)})
        if hedge_count >= 2:
            findings.append(
                Finding(
                    "warning",
                    "hedge_stacking",
                    f"Sentence stacks {hedge_count} hedges; one hedge "
                    f"calibrated to the evidence reads stronger: "
                    f"\"{sent[:120]}\"",
                    section,
                    lineno,
                )
            )
        # Long sentences.
        words = len(EN_WORD_RE.findall(sent))
        cjk = len(CJK_RE.findall(sent))
        if words > 45 or cjk > 140:
            findings.append(
                Finding(
                    "warning",
                    "long_sentence",
                    f"Sentence runs {words} English words / {cjk} CJK "
                    f"characters; consider splitting: "
                    f"\"{sent[:120]}\"",
                    section,
                    lineno,
                )
            )
        # Vague openers.
        if VAGUE_OPENER_RE.match(sent.strip()):
            findings.append(
                Finding(
                    "info",
                    "vague_sentence_opener",
                    f"Sentence opens with a pronoun whose antecedent "
                    f"the reader must guess: \"{sent[:120]}\"",
                    section,
                    lineno,
                )
            )
        # Duplicate sentences.
        norm = re.sub(r"[^a-z0-9\u4e00-\u9fff]+", " ", low).strip()
        if len(norm) >= 40:
            if norm in seen_sentences:
                first_section, first_line = seen_sentences[norm]
                findings.append(
                    Finding(
                        "warning",
                        "duplicate_sentence",
                        f"Sentence duplicates one at [{first_section}, "
                        f"line {first_line}]: \"{sent[:120]}\"",
                        section,
                        lineno,
                    )
                )
            else:
                seen_sentences[norm] = (section, lineno)


# ---------------------------------------------------------------- captions

def check_captions(lines_with_section, manifest, derived_values, findings):
    allowed = allowed_number_list(manifest, derived_values)
    declared = {}
    for kind in ("figures", "tables"):
        for item in manifest.get(kind, []):
            m = re.search(r"(\d+)", str(item.get("id", "")))
            if m:
                declared[(kind[:-1], int(m.group(1)))] = item
    quantities = {q.get("id"): q for q in effective_quantities(manifest)}
    captions = {}
    for lineno, text, section in lines_with_section:
        m = CAPTION_RE.match(text)
        if not m:
            continue
        word, num = m.group(1), int(m.group(2))
        kind = "table" if word in ("Table", "表") else "figure"
        captions[(kind, num)] = (lineno, text, section)
        item = declared.get((kind, num))
        supported_vals = []
        if item:
            for qid in item.get("supports", []):
                q = quantities.get(qid)
                if q:
                    supported_vals.extend(
                        av for av, _, _ in accepted_values(q, derived_values)
                    )
        caption_numbers = []
        rest = text[m.end():]
        for nm in NUMBER_RE.finditer(rest):
            tok = nm.group(0)
            if YEAR_RE.match(tok):
                continue
            val = norm_number(tok)
            if val is not None:
                caption_numbers.append((tok, val))
        for tok, val in caption_numbers:
            if not any(numbers_equal(val, av, atol) for av, _, atol in allowed):
                findings.append(
                    Finding(
                        "error",
                        "caption_number_mismatch",
                        f"Caption of {word} {num} reports {tok}, which "
                        f"matches no manifest quantity",
                        section,
                        lineno,
                    )
                )
        if caption_numbers and supported_vals:
            if not any(
                numbers_equal(val, sv, 1e-9)
                for _tok, val in caption_numbers
                for sv in supported_vals
            ):
                findings.append(
                    Finding(
                        "warning",
                        "caption_number_not_supported",
                        f"Caption of {word} {num} reports numbers, "
                        f"none of which is a quantity this "
                        f"{kind} supports",
                        section,
                        lineno,
                    )
                )
        if causal_allowed(manifest) is False:
            hits = causal_hits(text)
            if hits:
                findings.append(
                    Finding(
                        "warning",
                        "caption_causal_language",
                        f"Caption of {word} {num} uses causal wording "
                        f"({', '.join(sorted(set(hits))[:3])}) under a "
                        f"non-causal design; describe the trend, do "
                        f"not turn it into a cause",
                        section,
                        lineno,
                    )
                )
    for (kind, num), item in sorted(declared.items()):
        if (kind, num) not in captions:
            findings.append(
                Finding(
                    "warning",
                    "caption_missing",
                    f"{item.get('id')} is declared in the manifest "
                    f"but the draft carries no caption line for it",
                )
            )
    return captions


# ---------------------------------------------------------------- structure

def check_structure(lines_with_section, manifest, findings):
    section_names = []
    for _, _, section in lines_with_section:
        if section not in section_names:
            section_names.append(section)
    detail = {"sections_found": section_names, "order_ok": True,
              "declarations": []}
    required = manifest.get("required_sections", [])
    matched_indices = []
    for req in required:
        found = find_section(req, section_names)
        name = req.get("name") if isinstance(req, dict) else req
        if found is None:
            findings.append(
                Finding(
                    "error",
                    "missing_section",
                    f"Required section '{name}' is absent from the "
                    f"draft",
                )
            )
            matched_indices.append(None)
        else:
            matched_indices.append(section_names.index(found))
    present = [i for i in matched_indices if i is not None]
    if present != sorted(present):
        detail["order_ok"] = False
        findings.append(
            Finding(
                "warning",
                "section_out_of_order",
                "Required sections appear out of their declared "
                "order in the draft",
            )
        )

    # Abstract elements.
    abstract_name = None
    for sn in section_names:
        if is_abstract_section(sn):
            abstract_name = sn
            break
    if abstract_name is not None:
        abstract_text = "\n".join(
            t for _, t, s in lines_with_section if s == abstract_name
        )
        quantities = effective_quantities(manifest)
        has_quantity = False
        for q in quantities:
            if any(
                sec == abstract_name
                for _v, sec, _l, _m, _b in find_quantity_occurrences(
                    lines_with_section, q
                )
            ):
                has_quantity = True
                break
        if quantities and not has_quantity:
            findings.append(
                Finding(
                    "warning",
                    "abstract_no_quantities",
                    "Abstract reports none of the manifest quantities; "
                    "the primary result belongs in the abstract",
                    abstract_name,
                )
            )
        if not CONCLUSION_MARKER_RE.search(abstract_text):
            findings.append(
                Finding(
                    "warning",
                    "abstract_no_conclusion",
                    "Abstract carries no conclusion-strength sentence "
                    "(conclude/indicate/show or 表明/结论/提示)",
                    abstract_name,
                )
            )

    # Declarations.
    draft_text = "\n".join(t for _, t, _ in lines_with_section)
    for decl in manifest.get("declarations", []):
        field = decl.get("field", "")
        aliases = [field] + decl.get("aliases", [])
        found = any(a and a.lower() in draft_text.lower() for a in aliases)
        placeholder_only = False
        if found:
            for lineno, text, _section in lines_with_section:
                if any(a and a.lower() in text.lower() for a in aliases):
                    if "[AUTHOR:" in text or "[PENDING:" in text:
                        placeholder_only = True
                    break
        detail["declarations"].append(
            {"field": field, "found": found,
             "placeholder_only": placeholder_only,
             "declared_status": decl.get("status")}
        )
        if not found:
            findings.append(
                Finding(
                    "error",
                    "declaration_missing",
                    f"Declaration field '{field}' is absent from the "
                    f"draft (write it from the materials or as an "
                    f"[AUTHOR: ...] placeholder)",
                )
            )
        elif placeholder_only and decl.get("status") == "provided":
            findings.append(
                Finding(
                    "warning",
                    "declaration_placeholder_but_provided",
                    f"Declaration field '{field}' is provided in the "
                    f"materials but the draft carries only a "
                    f"placeholder",
                )
            )

    # Figure/table mentions (caption lines excluded).
    declared = {}
    for kind in ("figures", "tables"):
        for item in manifest.get(kind, []):
            m = re.search(r"(\d+)", str(item.get("id", "")))
            if m:
                declared[(kind[:-1], int(m.group(1)))] = item.get("id")
    mentioned = set()
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        if CAPTION_RE.match(text):
            continue
        for m in FIGURE_MENTION_RE.finditer(text):
            word, num = m.group(1), int(m.group(2))
            kind = "table" if word in ("Table", "表") else "figure"
            mentioned.add((kind, num))
            if (kind, num) not in declared:
                findings.append(
                    Finding(
                        "error",
                        "undeclared_figure_table",
                        f"Text mentions {word} {num}, which is not in "
                        f"the manifest",
                        section,
                        lineno,
                    )
                )
    for (kind, num), fid in sorted(declared.items()):
        if (kind, num) not in mentioned:
            findings.append(
                Finding(
                    "warning",
                    "unmentioned_figure_table",
                    f"{fid} is declared in the manifest but never "
                    f"mentioned in the draft text",
                )
            )

    # Word limits: total and per-section.
    limits = manifest.get("limits", {})
    limit = limits.get("word_count_max")
    total_words = sum(
        count_words(text)
        for _, text, section in lines_with_section
        if not is_references_section(section) and not text.lstrip().startswith("#")
    )
    if limit and total_words > limit:
        findings.append(
            Finding(
                "warning",
                "word_limit",
                f"Draft is {total_words} words (excluding references "
                f"and headings), over the declared limit of {limit}",
            )
        )
    for sec_name, sec_max in (limits.get("section_word_max") or {}).items():
        found = find_section(sec_name, section_names)
        if found is None:
            continue
        sec_words = sum(
            count_words(text)
            for _, text, section in lines_with_section
            if section == found and not text.lstrip().startswith("#")
        )
        if sec_words > sec_max:
            findings.append(
                Finding(
                    "warning",
                    "section_word_limit",
                    f"Section '{found}' is {sec_words} words, over "
                    f"its declared limit of {sec_max}",
                    found,
                )
            )
    detail["word_count_excl_references"] = total_words
    return detail


# ---------------------------------------------------------------- claim audit

def sentence_is_anchored(sent, section, claims_by_section, cited_keys_here,
                         quantity_alias_hits):
    if CITATION_RE.search(sent):
        return True
    if quantity_alias_hits:
        return True
    low = sent.lower()
    for claim in claims_by_section.get(section, []):
        for kw in claim.get("keywords", []):
            if kw and kw.lower() in low:
                return True
    return False


def check_claims(lines_with_section, manifest, claims_data, cited,
                 derived_values, findings):
    audit = {
        "claims_total": 0,
        "claims_written": 0,
        "claims_anchored": 0,
        "claims": [],
        "research_questions": [],
        "unanchored_sentences": [],
        "unanchored_total": 0,
    }
    section_names = []
    for _, _, section in lines_with_section:
        if section not in section_names:
            section_names.append(section)
    sections_text = {}
    for name in section_names:
        sections_text[name] = "\n".join(
            t for _, t, s in lines_with_section if s == name
        )
    quantities = {q.get("id"): q for q in effective_quantities(manifest)}
    # Quantity occurrences per section (values), for anchor checks.
    qty_sections = {}
    for qid, q in quantities.items():
        occ = {}
        for val, sec, _l, _m, _b in find_quantity_occurrences(lines_with_section, q):
            occ.setdefault(sec, []).append(val)
        qty_sections[qid] = occ
    results_name = find_section("Results", section_names) or find_section(
        "结果", section_names
    )
    allowed_causal = causal_allowed(manifest)

    claims = []
    if claims_data:
        claims = claims_data.get("claims", []) if isinstance(claims_data, dict) else []
    claims_by_section = {}
    for claim in claims:
        sec = find_section(claim.get("section", ""), section_names)
        if sec:
            claims_by_section.setdefault(sec, []).append(claim)

    for claim in claims:
        cid = claim.get("id", "?")
        sec = find_section(claim.get("section", ""), section_names)
        record = {"id": cid, "section": claim.get("section"),
                  "written": False, "anchored": False, "anchors": []}
        audit["claims_total"] += 1
        if sec is None:
            findings.append(
                Finding(
                    "warning",
                    "claim_section_missing",
                    f"Claim '{cid}' names section "
                    f"'{claim.get('section')}', which the draft "
                    f"does not contain",
                )
            )
            audit["claims"].append(record)
            continue
        sec_text = sections_text.get(sec, "")
        sec_low = sec_text.lower()
        keywords = [k for k in claim.get("keywords", []) if k]
        if keywords:
            written = all(k.lower() in sec_low for k in keywords)
        else:
            words = [
                w for w in re.split(r"\W+", str(claim.get("statement", "")).lower())
                if len(w) > 3
            ]
            written = bool(words) and (
                sum(1 for w in words if w in sec_low) / len(words) >= 0.6
            )
        record["written"] = written
        if written:
            audit["claims_written"] += 1
        else:
            findings.append(
                Finding(
                    "warning",
                    "claim_not_written",
                    f"Claim '{cid}' is in the ledger but its keywords "
                    f"do not appear in section '{sec}'",
                    sec,
                )
            )
        anchors_ok = True
        results_anchor = False
        for anchor in claim.get("anchors", []):
            atype = anchor.get("type")
            ref = anchor.get("ref")
            ok = False
            note = ""
            if atype == "quantity":
                if ref in quantities:
                    ok = sec in qty_sections.get(ref, {})
                    if results_name and results_name in qty_sections.get(ref, {}):
                        results_anchor = True
                    if not ok:
                        note = "quantity value not reported in claim section"
                else:
                    note = "quantity id not in manifest"
            elif atype == "reference":
                places = cited.get(ref, [])
                ok = any(s == sec for s, _l in places)
                if not ok:
                    note = "reference not cited in claim section"
            elif atype in ("figure", "table"):
                m = re.search(r"(\d+)", str(ref))
                ok = bool(m) and bool(
                    re.search(
                        (r"Figure|Fig\." if atype == "figure" else r"Table")
                        + r"\s*" + m.group(1) + r"\b",
                        sec_text,
                    )
                )
                if not ok:
                    note = f"{atype} not mentioned in claim section"
            elif atype == "material":
                ok = bool(ref)
                note = "declared material anchor (not machine-verified)"
            else:
                note = f"unknown anchor type '{atype}'"
            record["anchors"].append(
                {"type": atype, "ref": ref, "ok": ok, "note": note}
            )
            if not ok:
                anchors_ok = False
                findings.append(
                    Finding(
                        "warning",
                        "claim_anchor_not_in_section",
                        f"Claim '{cid}' anchor {atype}:{ref} does not "
                        f"resolve in section '{sec}' ({note})",
                        sec,
                    )
                )
        record["anchored"] = anchors_ok and bool(claim.get("anchors"))
        if record["anchored"]:
            audit["claims_anchored"] += 1
        if claim.get("strength") == "causal" and allowed_causal is False:
            findings.append(
                Finding(
                    "error",
                    "claim_strength_exceeds_design",
                    f"Claim '{cid}' is declared causal-strength but "
                    f"the study design does not earn causal claims",
                    sec,
                )
            )
        sec_low_name = sec.lower()
        if ("discussion" in sec_low_name or "conclusion" in sec_low_name
                or "讨论" in sec or "结论" in sec):
            if results_name and not results_anchor:
                findings.append(
                    Finding(
                        "warning",
                        "discussion_claim_without_results_anchor",
                        f"Claim '{cid}' in '{sec}' anchors to no "
                        f"quantity reported in Results; discussion "
                        f"and conclusion claims must trace back to "
                        f"results",
                        sec,
                    )
                )
        audit["claims"].append(record)

    # Research-question chain: stated early, answered in conclusion.
    design = design_of(manifest)
    intro_name = find_section("Introduction", section_names) or find_section(
        "引言", section_names
    )
    concl_name = find_section("Conclusion", section_names) or find_section(
        "结论", section_names
    )
    for rq in design.get("research_questions", []):
        keywords = [k for k in rq.get("keywords", []) if k]
        stated = bool(
            intro_name
            and all(k.lower() in sections_text.get(intro_name, "").lower()
                    for k in keywords)
        )
        answered = bool(
            concl_name
            and all(k.lower() in sections_text.get(concl_name, "").lower()
                    for k in keywords)
        )
        audit["research_questions"].append(
            {"id": rq.get("id"), "stated_in_introduction": stated,
             "answered_in_conclusion": answered}
        )
        if keywords and not stated:
            findings.append(
                Finding(
                    "warning",
                    "rq_not_stated",
                    f"Research question '{rq.get('id')}' keywords do "
                    f"not appear in the introduction; the aim must be "
                    f"stated where the reader can find it",
                    intro_name,
                )
            )
        if keywords and not answered:
            findings.append(
                Finding(
                    "warning",
                    "rq_not_answered",
                    f"Research question '{rq.get('id')}' keywords do "
                    f"not appear in the conclusion; the conclusion "
                    f"must answer the stated aim",
                    concl_name,
                )
            )

    # Unanchored factual sentences: explicit inventory. A sentence
    # is anchored when it carries a citation, matches a ledger
    # claim, or reports a manifest quantity (pattern match with an
    # accepted value) — a bare p-value anchors a significance claim.
    allowed = allowed_number_list(manifest, derived_values)
    eff_quantities = effective_quantities(manifest)

    def sentence_quantity_anchored(sent, section):
        probe = [(0, sent, section)]
        for q in eff_quantities:
            accepted = accepted_values(q, derived_values)
            for val, _sec, _l, _m, _b in find_quantity_occurrences(probe, q):
                if any(numbers_equal(val, av, atol) for av, _f, atol in accepted):
                    return True
        return False

    unanchored = []
    for sent, section, lineno in iter_sentences(lines_with_section):
        cleaned = CITATION_RE.sub(" ", FIGURE_MENTION_RE.sub(" ", sent))
        nums = [
            (m.group(0), norm_number(m.group(0)))
            for m in NUMBER_RE.finditer(cleaned)
        ]
        has_number = any(not YEAR_RE.match(tok) for tok, _v in nums)
        has_untraceable = any(
            v is not None
            and not YEAR_RE.match(tok)
            and not any(numbers_equal(v, av, atol) for av, _, atol in allowed)
            for tok, v in nums
        )
        trigger = (
            bool(causal_hits(sent))
            or bool(SIGNIFICANT_RE.search(sent))
            or bool(SUPERLATIVE_RE.search(sent))
            or any(rx.search(sent) for rx in ABSENCE_RES)
            or has_untraceable
            or (has_number and bool(REPORTING_RE.search(sent)))
        )
        if not trigger:
            continue
        if CITATION_RE.search(sent):
            continue
        low = sent.lower()
        claim_hit = any(
            kw and kw.lower() in low
            for claim in claims_by_section.get(section, [])
            for kw in claim.get("keywords", [])
        )
        if claim_hit:
            continue
        if sentence_quantity_anchored(sent, section):
            continue
        unanchored.append(
            {"section": section, "line": lineno, "sentence": sent[:200]}
        )
    audit["unanchored_total"] = len(unanchored)
    audit["unanchored_sentences"] = unanchored[:50]
    if unanchored:
        findings.append(
            Finding(
                "warning",
                "unanchored_claims",
                f"{len(unanchored)} factual sentence(s) carry no "
                f"evidence anchor (no citation, no manifest "
                f"quantity, no ledger claim); see claim_audit."
                f"unanchored_sentences in the JSON report",
            )
        )
    return audit


# ---------------------------------------------------------------- driver glue



# ---------------------------------------------------------------- argument quality (v4)

DECORATIVE_CITATION_RES = [
    re.compile(r"相关研究为本课题提供了背景依据"),
    re.compile(r"已有研究为本(研究|课题)提供了(背景|参考)"),
    re.compile(r"Related work provides background for this study", re.IGNORECASE),
    re.compile(r"provides (useful )?background for this (study|work)", re.IGNORECASE),
    re.compile(r"为本(研究|课题)提供了(背景|理论)依据"),
]

ABSTRACT_METHOD_CUES = [
    "method", "design", "sample", "participant", "runs", "measured",
    "assay", "survey", "interview", "方法", "设计", "样本", "纳入",
    "采用", "测定", "测量", "问卷", "访谈", "实验组", "对照组",
]
ABSTRACT_CONCLUSION_CUES = [
    "conclude", "conclusion", "indicate", "suggest", "show that",
    "demonstrate", "结论", "表明", "提示", "说明", "证实",
]
DISCUSSION_INTERPRETATION_CUES = [
    "compar", "consistent", "previously", "prior", "mechanism",
    "limitation", "implication", "future", "suggest", "remains",
    "对比", "一致", "既往", "机制", "解释", "局限", "提示", "未来",
    "差异", "原因", "可能",
]
RESULTS_COMPARISON_CUES = [
    "compar", "relative", "higher", "lower", "increase", "decrease",
    "improvement", "versus", "vs", "对照", "相对", "高于", "低于",
    "提高", "降低", "相比", "差异",
]


def _stem_token(token):
    t = token.lower()
    if t.endswith("ies") and len(t) > 4:
        t = t[:-3] + "y"
    elif t.endswith("es") and len(t) > 4:
        t = t[:-2]
    elif t.endswith("s") and len(t) > 3:
        t = t[:-1]
    return t[:5]


def _content_token_set(text):
    toks = set()
    for w in EN_WORD_RE.findall(text.lower()):
        if len(w) > 3:
            toks.add(_stem_token(w))
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        for i in range(len(run) - 1):
            toks.add(run[i:i + 2])
    return toks


def _sentence_citation_keys(sentence, manifest):
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    ref_list = list(manifest.get("references", []))
    style = str(manifest.get("citation_style", "")).lower()
    keys = []
    for m in CITATION_RE.finditer(sentence):
        if m.group(1) in refs and m.group(1) not in keys:
            keys.append(m.group(1))
    if style == "numbered":
        for m in NUMBERED_CITATION_RE.finditer(sentence):
            for part in re.split(r"\s*,\s*", m.group(1)):
                if "-" in part:
                    lo, hi = part.split("-", 1)
                    nums = range(int(lo), int(hi) + 1)
                else:
                    nums = [int(part)]
                for n in nums:
                    if 1 <= n <= len(ref_list):
                        k = ref_list[n - 1].get("key")
                        if k not in keys:
                            keys.append(k)
    ay_index = {}
    for key, ref in refs.items():
        surname = ref_surname(ref)
        year = ref.get("year")
        if surname and year:
            ay_index[(surname.lower(), int(year))] = key
    for m in re.finditer(r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?\s*\((\d{4})\)",
                         sentence):
        k = ay_index.get((m.group(1).lower(), int(m.group(2))))
        if k and k not in keys:
            keys.append(k)
    for pm in re.finditer(r"\(([^()]*\d{4}[^()]*)\)", sentence):
        for m in re.finditer(r"([A-Z][A-Za-z'’-]+)(?:\s+et\s+al\.)?,\s*(\d{4})",
                             pm.group(1)):
            k = ay_index.get((m.group(1).lower(), int(m.group(2))))
            if k and k not in keys:
                keys.append(k)
    for m in re.finditer(r"([\u4e00-\u9fff]{2,4})(?:等)?\s*[（(](\d{4})[)）]",
                         sentence):
        name, year = m.group(1), int(m.group(2))
        for key, ref in refs.items():
            if name in str(ref.get("authors", "")) and int(ref.get("year") or 0) == year:
                if key not in keys:
                    keys.append(key)
                break
    return keys


def check_argument_quality(lines_with_section, manifest, findings):
    """v4 gates: decorative citations, citation support, abstract
    elements, discussion interpretation, results comparison. These
    catch the failure mode where a draft passes numeric checks but
    reads as material stacking with citations that do not support
    their sentences."""
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    section_texts = {}
    for _ln, text, section in lines_with_section:
        section_texts.setdefault(section, []).append(text)

    def section_blob(canon_names):
        for name, texts in section_texts.items():
            if any(find_section({"name": cn, "aliases": []}, [name])
                   for cn in canon_names) or name in canon_names:
                return "\n".join(texts), name
        return "", None

    for sent, section, lineno in iter_sentences(lines_with_section):
        keys = _sentence_citation_keys(sent, manifest)
        if not keys:
            continue
        decorative = any(rx.search(sent) for rx in DECORATIVE_CITATION_RES)
        for key in keys:
            if decorative:
                findings.append(Finding(
                    "warning", "decorative_citation",
                    f"Citation [{key}] sits in a generic filler sentence that "
                    f"states nothing the reference could support; replace it "
                    f"with a content-bearing claim or remove the citation",
                    section, lineno))
                continue
            ref = refs.get(key, {})
            title = str(ref.get("title", "")).strip()
            if not title:
                continue
            bound_texts = manifest.get("citation_bindings", {}).get(key, [])
            sent_tokens = _content_token_set(sent)
            if any(len(sent_tokens & _content_token_set(bt)) >= 3
                   for bt in bound_texts):
                continue  # evidence-bound in the materials themselves
            if bool(CJK_RE.search(sent)) != bool(CJK_RE.search(title)):
                continue  # cross-language: token overlap cannot judge support
            overlap = len(sent_tokens & _content_token_set(title))
            has_number = any(not YEAR_RE.match(m.group(0))
                             for m in NUMBER_RE.finditer(
                                 CITATION_RE.sub(" ", sent)))
            if overlap == 0 and not has_number:
                findings.append(Finding(
                    "warning", "citation_support_weak",
                    f"Citation [{key}] shares no content term with the "
                    f"reference title '{title}'; verify the reference "
                    f"actually supports this sentence",
                    section, lineno))

    abstract_blob, abstract_name = section_blob(["Abstract", "摘要"])
    if abstract_blob:
        low = abstract_blob.lower()
        if not any(c in low or c in abstract_blob for c in ABSTRACT_METHOD_CUES):
            findings.append(Finding(
                "warning", "abstract_missing_element",
                "Abstract states no method/design element (design, sample, "
                "or measurement); add one sentence from the Methods facts",
                abstract_name))
        if not any(c in low or c in abstract_blob for c in ABSTRACT_CONCLUSION_CUES):
            findings.append(Finding(
                "warning", "abstract_missing_element",
                "Abstract states no conclusion element; close with a "
                "design-matched conclusion sentence",
                abstract_name))

    discussion_blob, discussion_name = section_blob(["Discussion", "讨论"])
    if discussion_blob:
        low = discussion_blob.lower()
        if not any(c in low or c in discussion_blob
                   for c in DISCUSSION_INTERPRETATION_CUES):
            findings.append(Finding(
                "warning", "discussion_no_interpretation",
                "Discussion contains no comparison, interpretation, or "
                "limitation content; interpret the principal finding "
                "against prior work and state fact-based limitations",
                discussion_name))

    if manifest.get("derived"):
        results_blob, results_name = section_blob(["Results", "结果"])
        if results_blob:
            low = results_blob.lower()
            if not any(c in low or c in results_blob
                       for c in RESULTS_COMPARISON_CUES):
                findings.append(Finding(
                    "warning", "results_no_comparison",
                    "Results reports derived change values but no sentence "
                    "compares the primary outcome with its comparator; add "
                    "the comparison narrative (values + derived change + p)",
                    results_name))
    return findings


def run_checks(draft_text, manifest, claims_data=None, draft_name="draft",
               manifest_name="manifest"):
    lines = draft_text.splitlines()
    sections = split_sections(lines)
    lines_with_section = []
    for name, sec_lines in sections:
        for lineno, text in sec_lines:
            lines_with_section.append((lineno, text, name))

    findings = []
    derived_checks, derived_values = compute_derived(manifest, findings)
    quantity_sections = check_quantities(
        lines_with_section, manifest, derived_values, findings
    )
    check_untraceable_numbers(lines_with_section, manifest, derived_values, findings)
    cited, _entries = check_citations(lines_with_section, manifest, findings)
    check_terminology(lines_with_section, manifest, findings)
    placeholders = check_placeholders(lines_with_section, findings)
    check_language(lines_with_section, manifest, findings)
    check_captions(lines_with_section, manifest, derived_values, findings)
    structure_detail = check_structure(lines_with_section, manifest, findings)
    claim_audit = check_claims(
        lines_with_section, manifest, claims_data, cited, derived_values, findings
    )
    check_argument_quality(lines_with_section, manifest, findings)

    severity_order = {"error": 0, "warning": 1, "info": 2}
    findings.sort(
        key=lambda f: (
            severity_order.get(f.severity, 3),
            f.type,
            f.section or "",
            f.line or 0,
            f.message,
        )
    )
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    infos = [f for f in findings if f.severity == "info"]
    by_type = {}
    for f in findings:
        by_type[f.type] = by_type.get(f.type, 0) + 1

    report = {
        "draft": draft_name,
        "manifest": manifest_name,
        "summary": {
            "errors": len(errors),
            "warnings": len(warnings),
            "placeholders": len(placeholders),
            "word_count_excl_references": structure_detail.get(
                "word_count_excl_references"
            ),
            "word_count_method": "English word tokens + CJK characters, "
                                 "excluding references and headings",
            "findings_by_type": dict(sorted(by_type.items())),
            "claims_total": claim_audit["claims_total"],
            "claims_written": claim_audit["claims_written"],
            "claims_anchored": claim_audit["claims_anchored"],
            "unanchored_claims": claim_audit["unanchored_total"],
        },
        "quantity_sections": quantity_sections,
        "derived_checks": derived_checks,
        "structure_detail": structure_detail,
        "claim_audit": claim_audit,
        "findings": [f.to_dict() for f in findings],
    }
    return report, findings, placeholders


def render_markdown(report, findings):
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    infos = [f for f in findings if f.severity == "info"]
    summary = report["summary"]
    md_lines = [
        "# Manuscript consistency report",
        "",
        f"- Draft: `{report['draft']}`",
        f"- Manifest: `{report['manifest']}`",
        f"- Errors: {summary['errors']}  Warnings: {summary['warnings']}  "
        f"Placeholders: {summary['placeholders']}",
        f"- Claims: {summary['claims_written']}/{summary['claims_total']} written, "
        f"{summary['claims_anchored']} anchored; "
        f"unanchored factual sentences: {summary['unanchored_claims']}",
        "",
    ]
    if report["derived_checks"]:
        md_lines.append("## Derived-number recomputation")
        md_lines.append("")
        for d in report["derived_checks"]:
            md_lines.append(
                f"- `{d['id']}`: declared {d['declared']}, recomputed "
                f"{d['recomputed']}, tolerance {d['tolerance']} — "
                f"{'OK' if d['ok'] else 'MISMATCH'}"
            )
        md_lines.append("")
    if report["quantity_sections"]:
        md_lines.append("## Quantity values by section (abstract = results = tables)")
        md_lines.append("")
        for qid, per_section in sorted(report["quantity_sections"].items()):
            parts = [
                f"{sec}: {vals}" for sec, vals in sorted(per_section.items())
            ]
            md_lines.append(f"- `{qid}` — " + ("; ".join(parts) if parts else "not reported"))
        md_lines.append("")
    unanchored = report["claim_audit"].get("unanchored_sentences", [])
    if unanchored:
        md_lines.append("## Unanchored factual sentences (need an anchor or removal)")
        md_lines.append("")
        for item in unanchored[:20]:
            md_lines.append(
                f"- [{item['section']}, line {item['line']}] {item['sentence']}"
            )
        if report["claim_audit"]["unanchored_total"] > 20:
            md_lines.append(
                f"- … and {report['claim_audit']['unanchored_total'] - 20} more "
                f"(see JSON report)"
            )
        md_lines.append("")
    for title, group in (
        ("Errors (must fix)", errors),
        ("Warnings (review)", warnings),
        ("Placeholders (author input needed)", infos),
    ):
        md_lines.append(f"## {title}")
        md_lines.append("")
        if not group:
            md_lines.append("- none")
        for f in group:
            loc = ""
            if f.section:
                loc = f" [{f.section}"
                if f.line:
                    loc += f", line {f.line}"
                loc += "]"
            md_lines.append(f"- ({f.type}) {f.message}{loc}")
        md_lines.append("")
    return "\n".join(md_lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", help="Manuscript draft (Markdown)")
    parser.add_argument("manifest", help="Materials manifest (JSON)")
    parser.add_argument("--claims", help="Claim ledger (JSON)")
    parser.add_argument("--out", help="Write JSON report here")
    parser.add_argument("--md", help="Write Markdown report here")
    args = parser.parse_args(argv)

    try:
        with open(args.draft, encoding="utf-8") as fh:
            draft_text = fh.read()
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
        claims_data = None
        if args.claims:
            with open(args.claims, encoding="utf-8") as fh:
                claims_data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2

    report, findings, _placeholders = run_checks(
        draft_text, manifest, claims_data,
        draft_name=args.draft, manifest_name=args.manifest,
    )
    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)
    md_text = render_markdown(report, findings)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(md_text)
    print(md_text)
    return 1 if report["summary"]["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
