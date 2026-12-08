#!/usr/bin/env python3
"""Consistency checker for evidence-grounded manuscript drafts.

Checks a Markdown manuscript draft against a materials manifest JSON:

  * numeric consistency  - each manifest quantity is reported with the
    same value everywhere it appears (abstract = results = tables)
  * untraceable numbers  - numeric tokens matching no manifest quantity
  * citation resolution  - every cited key exists in the manifest
    reference list; every listed reference is cited; the draft's own
    reference list matches the manifest (no phantom entries)
  * terminology          - non-canonical glossary variants flagged
  * placeholders         - [AUTHOR: ...], TODO, TBD, XX inventoried
  * structure            - required sections present; figures/tables
    mentioned; no mentions of figures/tables absent from the manifest;
    word-count limit when declared

Usage:
    python3 check_manuscript.py DRAFT.md MANIFEST.json
        [--out report.json] [--md report.md]

Exit codes: 0 = no errors, 1 = errors found, 2 = bad input.
Standard library only.
"""

import argparse
import json
import re
import sys

NUMBER_RE = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+\.\d+|\d+")
YEAR_RE = re.compile(r"^(19|20)\d\d$")
CITATION_RE = re.compile(r"\[@?([A-Za-z][\w:.-]*)\]")
PLACEHOLDER_RES = [
    re.compile(r"\[AUTHOR:[^\]]*\]"),
    re.compile(r"\bTODO\b"),
    re.compile(r"\bTBD\b"),
    re.compile(r"\bXX+\b"),
    re.compile(r"\?\?"),
]
FIGURE_MENTION_RE = re.compile(r"\b(Figure|Fig\.|Table|图|表)\s*(\d+)\b")


def norm_number(tok):
    """Normalize a numeric token to float, or None."""
    try:
        return float(tok.replace(",", ""))
    except ValueError:
        return None


def numbers_equal(a, b):
    return a is not None and b is not None and abs(a - b) < 1e-9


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


def split_sections(lines):
    """Return list of (section_name, [(lineno, text), ...]).

    Headings are Markdown ATX headings. Text before the first heading
    belongs to section '(preamble)'.
    """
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


def find_quantity_occurrences(draft_text, lines_with_section, quantity):
    """Yield (value_float, section, lineno, matched_text) occurrences.

    Prefers the quantity's regex `pattern` (one capture group for the
    number). Falls back to alias-line scanning.
    """
    pattern = quantity.get("pattern")
    if pattern:
        rx = re.compile(pattern, re.IGNORECASE)
        for lineno, text, section in lines_with_section:
            for m in rx.finditer(text):
                val = norm_number(m.group(1))
                if val is not None:
                    yield val, section, lineno, m.group(0)
        return
    aliases = [quantity.get("label", "")] + quantity.get("aliases", [])
    aliases = [a for a in aliases if a]
    for lineno, text, section in lines_with_section:
        low = text.lower()
        if any(a.lower() in low for a in aliases):
            for m in NUMBER_RE.finditer(text):
                val = norm_number(m.group(0))
                if val is not None:
                    yield val, section, lineno, m.group(0)


def check_quantities(lines_with_section, manifest, findings):
    quantities = manifest.get("quantities", [])
    all_values = []
    for q in quantities:
        vals = [q.get("value")] + list(q.get("alt_values", []))
        all_values.extend(v for v in vals if isinstance(v, (int, float)))
    for q in quantities:
        qid = q.get("id", q.get("label", "?"))
        accepted = [q.get("value")] + list(q.get("alt_values", []))
        accepted = [v for v in accepted if isinstance(v, (int, float))]
        occurrences = list(
            find_quantity_occurrences(None, lines_with_section, q)
        )
        seen_values = []
        for val, section, lineno, matched in occurrences:
            if any(numbers_equal(val, a) for a in accepted):
                seen_values.append(val)
                continue
            # In alias-fallback mode, numbers belonging to other
            # quantities on the same line are not this quantity.
            if not q.get("pattern") and any(
                numbers_equal(val, v) for v in all_values
            ):
                continue
            findings.append(
                Finding(
                    "error",
                    "numeric_mismatch",
                    f"Quantity '{qid}' reported as {val} but manifest "
                    f"value is {accepted[0] if accepted else '?'} "
                    f"(matched: '{matched.strip()}')",
                    section,
                    lineno,
                )
            )
        if not occurrences:
            findings.append(
                Finding(
                    "warning",
                    "quantity_not_reported",
                    f"Quantity '{qid}' (manifest value "
                    f"{accepted[0] if accepted else '?'}) never appears "
                    f"in the draft",
                )
            )


def allowed_number_set(manifest):
    allowed = set()
    for q in manifest.get("quantities", []):
        for v in [q.get("value")] + list(q.get("alt_values", [])):
            if isinstance(v, (int, float)):
                allowed.add(float(v))
    for v in manifest.get("allowed_numbers", []):
        if isinstance(v, (int, float)):
            allowed.add(float(v))
    # Figure/table numbers and small structural integers are allowed.
    for item in manifest.get("figures", []) + manifest.get("tables", []):
        m = re.search(r"(\d+)", str(item.get("id", "")))
        if m:
            allowed.add(float(m.group(1)))
    return allowed


def check_untraceable_numbers(lines_with_section, manifest, findings):
    allowed = allowed_number_set(manifest)
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        if text.lstrip().startswith("#"):
            continue
        # Strip citation keys and figure/table mentions first.
        cleaned = CITATION_RE.sub(" ", text)
        cleaned = FIGURE_MENTION_RE.sub(" ", cleaned)
        cleaned = re.sub(r"\[AUTHOR:[^\]]*\]", " ", cleaned)
        for m in NUMBER_RE.finditer(cleaned):
            tok = m.group(0)
            if YEAR_RE.match(tok):
                continue
            val = norm_number(tok)
            if val is None:
                continue
            if any(numbers_equal(val, a) for a in allowed):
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


def extract_citations(lines_with_section):
    """Return {key: [(section, lineno), ...]} for in-text citations."""
    cited = {}
    for lineno, text, section in lines_with_section:
        if is_references_section(section):
            continue
        for m in CITATION_RE.finditer(text):
            # Skip Markdown links [text](url).
            if m.end() < len(text) and text[m.end()] == "(":
                continue
            key = m.group(1)
            cited.setdefault(key, []).append((section, lineno))
    return cited


def extract_reference_list_keys(lines_with_section):
    """Keys listed in the draft's References section, [key] style."""
    keys = {}
    for lineno, text, section in lines_with_section:
        if not is_references_section(section):
            continue
        for m in CITATION_RE.finditer(text):
            keys[m.group(1)] = lineno
    return keys


def check_citations(lines_with_section, manifest, findings):
    refs = {r.get("key"): r for r in manifest.get("references", [])}
    cited = extract_citations(lines_with_section)
    listed = extract_reference_list_keys(lines_with_section)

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
        elif key not in listed:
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

    for key, lineno in sorted(listed.items()):
        if key not in refs:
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


def check_structure(lines_with_section, manifest, findings):
    section_names = []
    for _, _, section in lines_with_section:
        if section not in section_names:
            section_names.append(section)
    for required in manifest.get("required_sections", []):
        if not section_matches(required, section_names):
            name = (
                required.get("name")
                if isinstance(required, dict)
                else required
            )
            findings.append(
                Finding(
                    "error",
                    "missing_section",
                    f"Required section '{name}' is absent from the "
                    f"draft",
                )
            )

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

    limit = manifest.get("limits", {}).get("word_count_max")
    if limit:
        words = sum(
            len(text.split())
            for _, text, section in lines_with_section
            if not is_references_section(section)
        )
        if words > limit:
            findings.append(
                Finding(
                    "warning",
                    "word_limit",
                    f"Draft is {words} words (excluding references), "
                    f"over the declared limit of {limit}",
                )
            )
        return words
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("draft", help="Manuscript draft (Markdown)")
    parser.add_argument("manifest", help="Materials manifest (JSON)")
    parser.add_argument("--out", help="Write JSON report here")
    parser.add_argument("--md", help="Write Markdown report here")
    args = parser.parse_args(argv)

    try:
        with open(args.draft, encoding="utf-8") as fh:
            draft_text = fh.read()
        with open(args.manifest, encoding="utf-8") as fh:
            manifest = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"bad input: {exc}", file=sys.stderr)
        return 2

    lines = draft_text.splitlines()
    sections = split_sections(lines)
    lines_with_section = []
    for name, sec_lines in sections:
        for lineno, text in sec_lines:
            lines_with_section.append((lineno, text, name))

    findings = []
    check_quantities(lines_with_section, manifest, findings)
    check_untraceable_numbers(lines_with_section, manifest, findings)
    check_citations(lines_with_section, manifest, findings)
    check_terminology(lines_with_section, manifest, findings)
    placeholders = check_placeholders(lines_with_section, findings)
    word_count = check_structure(lines_with_section, manifest, findings)

    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warning"]
    infos = [f for f in findings if f.severity == "info"]

    report = {
        "draft": args.draft,
        "manifest": args.manifest,
        "summary": {
            "errors": len(errors),
            "warnings": len(warnings),
            "placeholders": len(placeholders),
            "word_count_excl_references": word_count,
        },
        "findings": [f.to_dict() for f in findings],
    }

    if args.out:
        with open(args.out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)

    md_lines = [
        "# Manuscript consistency report",
        "",
        f"- Draft: `{args.draft}`",
        f"- Manifest: `{args.manifest}`",
        f"- Errors: {len(errors)}  Warnings: {len(warnings)}  "
        f"Placeholders: {len(placeholders)}",
        "",
    ]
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
    md_text = "\n".join(md_lines)
    if args.md:
        with open(args.md, "w", encoding="utf-8") as fh:
            fh.write(md_text)

    print(md_text)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
