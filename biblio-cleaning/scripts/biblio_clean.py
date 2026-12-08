#!/usr/bin/env python3
"""biblio_clean.py — auditable cleaning of literature-extraction records.

Cleans a batch of records extracted from papers (bibliographic identity
fields plus extracted indicator values with units and experimental
conditions) under an explicit, versioned rule library:

  * field mapping across extraction tools (aliases -> canonical fields),
    unmapped columns reported, never silently dropped;
  * encoding repair (HTML entities, LaTeX escapes, UTF-8 mojibake) with
    before/after logging;
  * identifier normalisation and syntax validation (DOI / PMID / arXiv)
    — invalid identifiers are flagged and kept verbatim, never invented;
  * author-name normalisation to a declared convention, originals kept;
  * journal-title and substance/indicator synonym unification through
    explicit mapping tables only (no fuzzy guessing);
  * unit conversion with compound units, magnitude prefixes and
    interval values: original value + unit, formula, factor and
    precision are all recorded; unknown units are flagged untouched;
  * duplicate handling that separates *duplicate records* (same paper,
    same indicator, same substance, same conditions, same value) from
    *duplicate experiments* (different conditions — always kept
    separate) and from *value conflicts* (same key, different values —
    kept and queued for human adjudication; literal conversion never
    substitutes scientific judgement);
  * a reversible change log: every changed cell carries record id,
    field, before, after, rule id and the source location in the
    original paper, so any output value traces back to an input row
    and a rule.

Modes:
  profile  report per-field completeness and defect counts, change
           nothing;
  clean    apply the rule library and write cleaned_records.csv,
           changes.json, quality.json and pending.json.

Stdlib only. Deterministic: same input + same config -> byte-identical
outputs. The raw input is opened read-only; its SHA-256 is stamped
into every output.
"""

import argparse
import csv
import difflib
import hashlib
import html
import io
import json
import re
import sys
from pathlib import Path

# --------------------------------------------------------------------------
# Rule ids (must match the rule library in the config; stamped into logs)
# --------------------------------------------------------------------------
R_FIELD_MAP = "R-FLD-01"      # column alias -> canonical field
R_ENC_ENTITY = "R-ENC-01"     # HTML entity unescape
R_ENC_LATEX = "R-ENC-02"      # LaTeX escape cleanup
R_ENC_MOJIBAKE = "R-ENC-03"   # UTF-8 mojibake repair
R_DOI_NORM = "R-ID-01"        # DOI prefix/case normalisation
R_DOI_INVALID = "R-ID-02"     # DOI syntax invalid -> flag
R_PMID = "R-ID-03"            # PMID/arXiv syntax check
R_AUTHOR = "R-AU-01"          # author convention normalisation
R_JOURNAL = "R-JN-01"         # journal variant -> canonical title
R_YEAR = "R-DT-01"            # year validation
R_SYN_SUB = "R-SY-01"         # substance synonym -> canonical
R_SYN_IND = "R-SY-02"         # indicator synonym -> canonical
R_UNIT_ALIAS = "R-UN-01"      # unit string alias normalisation
R_UNIT_CONV = "R-UN-02"       # unit conversion to target unit
R_UNIT_INTERVAL = "R-UN-03"   # interval value conversion
R_UNIT_UNKNOWN = "R-UN-04"    # unknown unit -> flag, untouched
R_VALUE_PARSE = "R-VA-01"     # numeric parse (separators, sci notation)
R_VALUE_UNC = "R-VA-02"       # "a ± b" split into value + uncertainty
R_VALUE_CENSORED = "R-VA-03"  # "<x" censored value handling
R_MISSING = "R-MS-01"         # missing token -> marker, never filled
R_DUP_RECORD = "R-DD-01"      # duplicate record merged
R_DUP_CONFLICT = "R-DD-02"    # same key, different values -> pending
R_DUP_FUZZY = "R-DD-03"       # fuzzy bibliographic pair -> adjudication

DOI_RE = re.compile(r"^10\.\d{4,9}/\S+$")
ARXIV_RE = re.compile(r"^(\d{4}\.\d{4,5}(v\d+)?|[a-z-]+(\.[A-Z]{2})?/\d{7}(v\d+)?)$")
NUM_RE = re.compile(r"^[+-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?([eE][+-]?\d+)?$")
INTERVAL_RE = re.compile(
    r"^([+-]?[\d,]*\.?\d+(?:[eE][+-]?\d+)?)\s*(?:–|—|~|-|to)\s*"
    r"([+-]?[\d,]*\.?\d+(?:[eE][+-]?\d+)?)$")
UNC_RE = re.compile(
    r"^([+-]?[\d,]*\.?\d+(?:[eE][+-]?\d+)?)\s*(?:±|\+/-)\s*"
    r"([+-]?[\d,]*\.?\d+(?:[eE][+-]?\d+)?)$")
CENSORED_RE = re.compile(r"^([<>≤≥])\s*([+-]?[\d,]*\.?\d+(?:[eE][+-]?\d+)?)$")
MOJIBAKE_HINTS = ("Ã", "Â", "Î", "â€", "æ", "ç", "å", "ï¼", "ã€")

LATEX_MAP = [
    (r"\$", "$"), (r"\%", "%"), (r"\&", "&"), (r"\_", "_"),
    (r"\mu", "μ"), (r"\alpha", "α"), (r"\beta", "β"), (r"\gamma", "γ"),
    (r"\delta", "δ"), (r"\lambda", "λ"), (r"\pm", "±"),
    (r"\times", "×"), (r"\degree", "°"), (r"\circ", "°"),
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_csv(path: Path):
    raw = path.read_bytes()
    digest = sha256_bytes(raw)
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ValueError(f"cannot decode {path} as utf-8-sig or gb18030")
    reader = csv.DictReader(io.StringIO(text))
    rows = [dict(r) for r in reader]
    return rows, reader.fieldnames or [], digest


def norm_space(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip()


def norm_key(s: str) -> str:
    return norm_space(s).lower()


def decimals_of(num_str: str) -> int:
    m = re.search(r"\.(\d+)", num_str.replace(",", ""))
    return len(m.group(1)) if m else 0


def fmt_num(x: float, decimals: int) -> str:
    s = f"{x:.{decimals}f}"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s not in ("-0", "") else "0"


# --------------------------------------------------------------------------
# Field-level repairs. Each returns (new_value, [(rule_id, reason), ...]).
# --------------------------------------------------------------------------

def repair_encoding(value: str):
    """Return (repaired, [(rule_id, reason, before, after), ...]) with
    stepwise before/after so each log entry is individually true."""
    events = []
    v = value
    if "&" in v and ";" in v:
        u = html.unescape(v)
        if u != v:
            events.append((R_ENC_ENTITY, "HTML entities unescaped", v, u))
            v = u
    if "\\" in v:
        u = v
        for src, dst in LATEX_MAP:
            u = u.replace(src, dst)
        u = re.sub(r"\\text\{([^}]*)\}", r"\1", u)
        u = u.replace("$", "")
        if u != v:
            events.append((R_ENC_LATEX, "LaTeX escapes cleaned", v, u))
            v = u
    if any(h in v for h in MOJIBAKE_HINTS):
        for enc in ("cp1252", "latin-1"):
            try:
                cand = v.encode(enc).decode("utf-8")
            except (UnicodeEncodeError, UnicodeDecodeError):
                continue
            bad_before = sum(v.count(h) for h in MOJIBAKE_HINTS)
            bad_after = sum(cand.count(h) for h in MOJIBAKE_HINTS)
            if bad_after < bad_before:
                events.append((R_ENC_MOJIBAKE,
                               f"UTF-8 mojibake repaired via {enc} round-trip",
                               v, cand))
                v = cand
                break
    return v, events


def normalise_doi(raw: str):
    v = norm_space(raw)
    low = v.lower()
    for prefix in ("https://doi.org/", "http://doi.org/",
                   "https://dx.doi.org/", "http://dx.doi.org/", "doi:"):
        if low.startswith(prefix):
            v = v[len(prefix):]
            break
    v = v.strip().rstrip(".,;").lower()
    return v


def parse_authors(raw: str):
    """Return (normalised 'Surname I.; ...', first_surname, ok)."""
    text = norm_space(raw)
    if not text:
        return "", "", True
    parts = re.split(r"\s*;\s*|\s+and\s+", text)
    out, first_surname, ok = [], "", True
    for part in parts:
        part = part.strip().rstrip(",")
        if not part:
            continue
        surname, initials = "", ""
        if "," in part:  # "Zhang, Wei" or "Zhang, W."
            sur, rest = part.split(",", 1)
            surname = sur.strip()
            initials = "".join(w[0].upper() for w in re.findall(r"[A-Za-z]+", rest))
        else:
            words = part.split()
            if len(words) == 1:
                surname, initials = words[0], ""
            elif all(len(w.rstrip(".")) == 1 for w in words[1:]):
                surname = words[0]  # "Zhang W" / "Zhang W."
                initials = "".join(w[0].upper() for w in words[1:])
            else:  # "Wei Zhang"
                surname = words[-1]
                initials = "".join(w[0].upper() for w in words[:-1])
        if not surname:
            ok = False
            continue
        if not first_surname:
            first_surname = surname
        out.append(f"{surname} {'.'.join(initials)}." if initials else surname)
    return "; ".join(out), first_surname, ok and bool(out)


def lookup(mapping: dict, value: str):
    """Exact lookup, then whitespace/case-normalised lookup. No fuzzy.

    A value that already equals a canonical target (a map value) counts
    as mapped with no change — it is not reported as unmapped.
    """
    if value in mapping:
        return mapping[value], "exact"
    nk = norm_key(value)
    for k, v in mapping.items():
        if norm_key(k) == nk:
            return v, "normalised"
    for v in mapping.values():
        if norm_key(v) == nk:
            return v, "already-canonical"
    return None, None


def parse_number(s: str):
    s = norm_space(s)
    if not NUM_RE.match(s):
        return None
    return float(s.replace(",", ""))


# --------------------------------------------------------------------------
# Main cleaning pipeline
# --------------------------------------------------------------------------

class Cleaner:
    def __init__(self, config: dict):
        self.cfg = config
        self.changes = []
        self.pending = []
        self.flags = {}          # record_id -> set of flag strings
        self.unmapped = {"fields": [], "journals": [], "substances": [],
                         "indicators": [], "units": []}

    # -- logging helpers ----------------------------------------------------
    def log(self, rule_id, rec, field, before, after, reason):
        self.changes.append({
            "rule_id": rule_id, "record_id": rec.get("record_id", ""),
            "field": field, "before": before, "after": after,
            "reason": reason,
            "source_paper": rec.get("source_paper", ""),
            "source_location": rec.get("source_location", ""),
        })

    def flag(self, rec, flag):
        self.flags.setdefault(rec.get("record_id", ""), set()).add(flag)

    def pend(self, kind, rec, detail):
        self.pending.append({
            "type": kind, "record_id": rec.get("record_id", ""),
            "detail": detail,
            "source_paper": rec.get("source_paper", ""),
            "source_location": rec.get("source_location", ""),
        })

    # -- step 1: field mapping ----------------------------------------------
    def map_fields(self, rows, headers):
        field_map = self.cfg.get("field_map", {})
        canonical = self.cfg.get("canonical_fields", [])
        rename, unmapped = {}, []
        for h in headers:
            target = field_map.get(h, h if h in canonical else None)
            if target:
                rename[h] = target
            else:
                unmapped.append(h)
                rename[h] = h  # carried through, reported
        self.unmapped["fields"] = sorted(unmapped)
        mapped = []
        for r in rows:
            nr = {}
            for h, v in r.items():
                nr[rename[h]] = v if v is not None else ""
            for f in canonical:
                nr.setdefault(f, "")
            mapped.append(nr)
        return mapped

    # -- step 2: per-record repairs ------------------------------------------
    def repair_record(self, rec):
        missing_tokens = set(self.cfg.get("missing_tokens", [""]))
        text_fields = ["title", "authors", "journal", "substance",
                       "indicator", "condition", "source_paper",
                       "source_location"]
        for f in text_fields:
            if rec.get(f):
                new, events = repair_encoding(rec[f])
                for rule_id, reason, before, after in events:
                    self.log(rule_id, rec, f, before, after, reason)
                rec[f] = new
        # missing tokens first, so later rules see true emptiness
        for f in self.cfg.get("canonical_fields", []):
            v = rec.get(f, "")
            if isinstance(v, str) and norm_space(v) in missing_tokens \
                    and norm_space(v) != "":
                self.log(R_MISSING, rec, f, v, "",
                         "missing token normalised to marker; value not invented")
                rec[f] = ""
        # DOI
        raw_doi = rec.get("doi", "")
        if raw_doi:
            nd = normalise_doi(raw_doi)
            if nd != raw_doi:
                self.log(R_DOI_NORM, rec, "doi", raw_doi, nd,
                         "DOI prefix stripped, lowercased")
            rec["doi_original"] = raw_doi
            if DOI_RE.match(nd):
                rec["doi"] = nd
            else:
                rec["doi"] = nd
                self.flag(rec, "invalid_doi")
                self.log(R_DOI_INVALID, rec, "doi", raw_doi, nd,
                         "DOI fails syntax ^10.\\d{4,9}/\\S+$; kept, not invented")
                self.pend("invalid_doi", rec,
                          f"DOI {raw_doi!r} fails syntax validation")
        # PMID / arXiv (only when the columns exist)
        for f, pat, label in (("pmid", re.compile(r"^\d+$"), "PMID"),
                              ("arxiv", ARXIV_RE, "arXiv id")):
            v = rec.get(f, "")
            if v and not pat.match(norm_space(v)):
                self.flag(rec, f"invalid_{f}")
                self.log(R_PMID, rec, f, v, v,
                         f"{label} fails syntax check; kept verbatim")
                self.pend(f"invalid_{f}", rec, f"{label} {v!r} fails syntax check")
        # authors
        if rec.get("authors"):
            norm_auth, first_sur, ok = parse_authors(rec["authors"])
            rec["first_author_surname"] = first_sur
            if ok and norm_auth != rec["authors"]:
                self.log(R_AUTHOR, rec, "authors", rec["authors"], norm_auth,
                         "authors normalised to 'Surname I.' convention; original preserved")
                rec["authors_original"] = rec["authors"]
                rec["authors"] = norm_auth
            elif not ok:
                self.flag(rec, "author_unparsed")
                self.pend("author_unparsed", rec,
                          f"authors {rec['authors']!r} could not be parsed")
        # journal
        if rec.get("journal"):
            canon, how = lookup(self.cfg.get("journal_map", {}), rec["journal"])
            if canon:
                if canon != rec["journal"]:
                    self.log(R_JOURNAL, rec, "journal", rec["journal"], canon,
                             f"journal variant unified via mapping table ({how} match)")
                    rec["journal"] = canon
            else:
                self.unmapped["journals"].append(rec["journal"])
        # year
        if rec.get("year"):
            y = norm_space(rec["year"])
            lo, hi = self.cfg.get("year_range", [1800, 2100])
            if re.match(r"^\d{4}$", y) and lo <= int(y) <= hi:
                if y != rec["year"]:
                    self.log(R_YEAR, rec, "year", rec["year"], y, "year trimmed")
                    rec["year"] = y
            else:
                self.flag(rec, "invalid_year")
                self.log(R_YEAR, rec, "year", rec["year"], rec["year"],
                         f"year outside declared range {lo}-{hi} or malformed; kept")
                self.pend("invalid_year", rec, f"year {rec['year']!r} invalid")
        # synonyms (explicit tables only)
        syn = self.cfg.get("synonym_map", {})
        for field, rule_id, bucket in (
                ("substance", R_SYN_SUB, "substances"),
                ("indicator", R_SYN_IND, "indicators")):
            if rec.get(field):
                canon, how = lookup(syn.get(field, {}), rec[field])
                if canon:
                    if canon != rec[field]:
                        self.log(rule_id, rec, field, rec[field], canon,
                                 f"synonym unified via explicit table ({how} match)")
                        rec[field] = canon
                else:
                    self.unmapped[bucket].append(rec[field])
        return rec

    # -- step 3: value + unit -------------------------------------------------
    def convert_value(self, rec):
        raw_val, raw_unit = rec.get("value", ""), rec.get("unit", "")
        rec["value_original"] = raw_val
        rec["unit_original"] = raw_unit
        rec.setdefault("value_type", "")
        rec.setdefault("uncertainty", "")
        if not norm_space(raw_val):
            return rec
        unit_table = self.cfg.get("unit_table", {})
        unit_alias = self.cfg.get("unit_alias", {})
        targets = self.cfg.get("target_units", {})
        unit = norm_space(raw_unit)
        if unit in unit_alias and unit_alias[unit] != unit:
            self.log(R_UNIT_ALIAS, rec, "unit", unit, unit_alias[unit],
                     "unit string alias normalised")
            unit = unit_alias[unit]
        unit_info = unit_table.get(unit)
        if raw_unit and unit_info is None:
            self.flag(rec, "unknown_unit")
            self.log(R_UNIT_UNKNOWN, rec, "unit", raw_unit, raw_unit,
                     "unit not in conversion table; value left untouched")
            self.pend("unknown_unit", rec,
                      f"unit {raw_unit!r} has no conversion rule")
            self.unmapped["units"].append(raw_unit)
            rec["value_type"] = "unconverted"
            return rec
        target = targets.get(unit_info["dimension"]) if unit_info else None
        factor = 1.0
        if unit_info and target and target != unit:
            factor = unit_info["to_base"] / unit_table[target]["to_base"]
        out_unit = target if (unit_info and target) else unit

        def conv(x, dec):
            # Preserve the original's decimal precision, shifted by the
            # conversion factor's magnitude so small converted values
            # (e.g. 0.1 μg/L -> 0.0001 mg/L) are not rounded to "0".
            import math
            shift = round(math.log10(factor)) if factor > 0 else 0
            dec_out = max(0, dec - shift)
            out = fmt_num(x * factor, dec_out)
            if out == "0" and x != 0:
                out = f"{x * factor:.6g}"
            return out

        v = norm_space(raw_val)
        m = UNC_RE.match(v)
        if m:
            base, unc = parse_number(m.group(1)), parse_number(m.group(2))
            dec = decimals_of(m.group(1))
            rec["value"] = conv(base, dec)
            rec["uncertainty"] = conv(unc, decimals_of(m.group(2)))
            rec["value_type"] = "point"
            self.log(R_VALUE_UNC, rec, "value", raw_val,
                     f"{rec['value']} ± {rec['uncertainty']}",
                     "'a ± b' split into value + uncertainty")
            if factor != 1.0:
                self.log(R_UNIT_CONV, rec, "unit", unit, out_unit,
                         f"× {factor:g} ({unit} -> {out_unit})")
            rec["unit"] = out_unit
            return rec
        m = CENSORED_RE.match(v)
        if m:
            bound = parse_number(m.group(2))
            dec = decimals_of(m.group(2))
            rec["value"] = ""
            rec["value_type"] = "censored"
            rec["censor_bound"] = conv(bound, dec)
            rec["censor_direction"] = m.group(1)
            self.flag(rec, "censored_value")
            self.log(R_VALUE_CENSORED, rec, "value", raw_val,
                     f"{m.group(1)}{rec['censor_bound']}",
                     "censored bound kept as bound, not as a measured value")
            if factor != 1.0:
                self.log(R_UNIT_CONV, rec, "unit", unit, out_unit,
                         f"× {factor:g} ({unit} -> {out_unit})")
            rec["unit"] = out_unit
            return rec
        m = INTERVAL_RE.match(v)
        if m:
            lo, hi = parse_number(m.group(1)), parse_number(m.group(2))
            if lo is not None and hi is not None and lo <= hi:
                dec = max(decimals_of(m.group(1)), decimals_of(m.group(2)))
                rec["value"] = f"{conv(lo, dec)}–{conv(hi, dec)}"
                rec["value_type"] = "interval"
                self.log(R_UNIT_INTERVAL, rec, "value", raw_val, rec["value"],
                         f"interval bounds converted × {factor:g} ({unit} -> {out_unit})")
                rec["unit"] = out_unit
                return rec
        num = parse_number(v)
        if num is None:
            self.flag(rec, "value_unparsed")
            self.pend("value_unparsed", rec,
                      f"value {raw_val!r} is not numeric, interval or censored form")
            rec["value_type"] = "unparsed"
            return rec
        dec = decimals_of(v)
        new_val = conv(num, dec)
        rec["value_type"] = "point"
        if new_val != v:
            rule = R_UNIT_CONV if factor != 1.0 else R_VALUE_PARSE
            reason = (f"× {factor:g} ({unit} -> {out_unit}); original preserved"
                      if factor != 1.0 else
                      "numeric format normalised (separators/notation)")
            self.log(rule, rec, "value", raw_val, new_val, reason)
        if factor != 1.0:
            self.log(R_UNIT_CONV, rec, "unit", unit, out_unit,
                     f"target unit for dimension {unit_info['dimension']}")
        rec["value"] = new_val
        rec["unit"] = out_unit
        return rec

    # -- step 4: identity keys + dedup ----------------------------------------
    def paper_key(self, rec):
        doi = rec.get("doi", "")
        if doi and DOI_RE.match(doi):
            return "doi:" + doi
        title = re.sub(r"[^a-z0-9]+", " ", norm_key(rec.get("title", ""))).strip()
        return (f"title:{title}|{norm_key(rec.get('first_author_surname',''))}"
                f"|{rec.get('year','')}")

    def record_key(self, rec):
        cond = norm_key(rec.get("condition", ""))
        return (self.paper_key(rec), norm_key(rec.get("indicator", "")),
                norm_key(rec.get("substance", "")), cond)

    def values_equal(self, a, b):
        if a.get("value_type") != b.get("value_type"):
            return False
        tol = self.cfg.get("value_tolerance_rel", 0.001)
        va, vb = a.get("value", ""), b.get("value", "")
        if a.get("value_type") == "point":
            try:
                fa, fb = float(va), float(vb)
            except ValueError:
                return va == vb
            return abs(fa - fb) <= tol * max(abs(fa), abs(fb), 1e-12)
        if a.get("value_type") == "censored":
            return (a.get("censor_bound") == b.get("censor_bound")
                    and a.get("censor_direction") == b.get("censor_direction"))
        return va == vb

    def dedup(self, records):
        kept, merged, conflicts = [], [], []
        groups = {}
        for rec in records:
            groups.setdefault(self.record_key(rec), []).append(rec)
        canonical = self.cfg.get("canonical_fields", [])

        def completeness(r):
            return sum(1 for f in canonical if norm_space(str(r.get(f, ""))))

        for key in sorted(groups, key=lambda k: str(k)):
            grp = groups[key]
            if len(grp) == 1:
                kept.append(grp[0])
                continue
            grp_sorted = sorted(grp, key=lambda r: (-completeness(r),
                                                    r.get("record_id", "")))
            survivor = grp_sorted[0]
            same, diff = [survivor], []
            for other in grp_sorted[1:]:
                (same if self.values_equal(survivor, other) else diff).append(other)
            kept.append(survivor)
            for dup in same[1:]:
                merged.append({"dropped": dup.get("record_id", ""),
                               "survivor": survivor.get("record_id", ""),
                               "key": list(key)})
                self.log(R_DUP_RECORD, dup, "record", dup.get("record_id", ""),
                         survivor.get("record_id", ""),
                         "duplicate record: same paper+indicator+substance+"
                         "conditions and equal converted value; most complete kept")
            for other in diff:
                kept.append(other)
                self.flag(other, "value_conflict")
                self.flag(survivor, "value_conflict")
                conflicts.append({"key": list(key),
                                  "records": [survivor.get("record_id", ""),
                                              other.get("record_id", "")],
                                  "values": [survivor.get("value", ""),
                                             other.get("value", "")]})
                self.log(R_DUP_CONFLICT, other, "value",
                         survivor.get("value", ""), other.get("value", ""),
                         "same identity key, different values: both kept; "
                         "scientific adjudication required, not merged")
                self.pend("value_conflict", other,
                          f"conflicts with {survivor.get('record_id','')} "
                          f"({survivor.get('value','')} {survivor.get('unit','')} @ "
                          f"{survivor.get('source_location','')}) vs "
                          f"({other.get('value','')} {other.get('unit','')} @ "
                          f"{other.get('source_location','')})")
        # fuzzy bibliographic pairs across different paper keys
        threshold = self.cfg.get("fuzzy_title_threshold", 0.92)
        by_key = {}
        for rec in kept:
            by_key.setdefault(self.paper_key(rec), rec)
        keys = sorted(by_key)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                a, b = by_key[keys[i]], by_key[keys[j]]
                ta = re.sub(r"[^a-z0-9]+", " ", norm_key(a.get("title", "")))
                tb = re.sub(r"[^a-z0-9]+", " ", norm_key(b.get("title", "")))
                if not ta or not tb:
                    continue
                sim = difflib.SequenceMatcher(None, ta, tb).ratio()
                if sim >= threshold:
                    self.pend("fuzzy_bibliographic_pair", b,
                              f"title similarity {sim:.3f} with "
                              f"{a.get('record_id','')} but different paper keys; "
                              "adjudicate before merging")
                    self.log(R_DUP_FUZZY, b, "title", b.get("title", ""),
                             b.get("title", ""),
                             f"fuzzy pair with {a.get('record_id','')} "
                             f"(similarity {sim:.3f}); queued, not merged")
        kept.sort(key=lambda r: r.get("record_id", ""))
        return kept, merged, conflicts


# --------------------------------------------------------------------------
# Reporting
# --------------------------------------------------------------------------

def completeness(records, fields, missing_tokens=("",)):
    tokens = set(missing_tokens)
    out = {}
    for f in fields:
        filled = sum(1 for r in records
                     if norm_space(str(r.get(f, ""))) not in tokens)
        out[f] = {"filled": filled, "total": len(records),
                  "rate": round(filled / len(records), 4) if records else None}
    return out


def defect_counts(records, cfg):
    unit_table = cfg.get("unit_table", {})
    missing_tokens = set(cfg.get("missing_tokens", [""]))
    counts = {"invalid_doi": 0, "unknown_unit": 0, "missing_cells": 0,
              "mojibake_suspect": 0, "unparsed_value": 0,
              "censored_values": 0}
    for r in records:
        d = r.get("doi", "")
        if d and not DOI_RE.match(normalise_doi(d)):
            counts["invalid_doi"] += 1
        u = norm_space(r.get("unit", ""))
        if u and u not in unit_table and u not in cfg.get("unit_alias", {}):
            counts["unknown_unit"] += 1
        for f in cfg.get("canonical_fields", []):
            if norm_space(str(r.get(f, ""))) in missing_tokens:
                counts["missing_cells"] += 1
        for f in ("title", "substance", "indicator"):
            if any(h in str(r.get(f, "")) for h in MOJIBAKE_HINTS):
                counts["mojibake_suspect"] += 1
                break
        v = norm_space(r.get("value", ""))
        if CENSORED_RE.match(v) or r.get("value_type") == "censored":
            counts["censored_values"] += 1
        elif v and parse_number(v) is None and not INTERVAL_RE.match(v) \
                and not UNC_RE.match(v):
            counts["unparsed_value"] += 1
    return counts


def run_profile(rows, headers, cfg, digest):
    cleaner = Cleaner(cfg)
    mapped = cleaner.map_fields(rows, headers)
    return {
        "input_sha256": digest, "rows": len(mapped),
        "rules_version": cfg.get("rules_version", ""),
        "unmapped_fields": cleaner.unmapped["fields"],
        "completeness": completeness(mapped, cfg.get("canonical_fields", []), cfg.get("missing_tokens", [""])),
        "defects": defect_counts(mapped, cfg),
    }


def run_clean(rows, headers, cfg, digest):
    cleaner = Cleaner(cfg)
    mapped = cleaner.map_fields(rows, headers)
    before_completeness = completeness(mapped, cfg.get("canonical_fields", []), cfg.get("missing_tokens", [""]))
    before_defects = defect_counts(mapped, cfg)
    repaired = [cleaner.convert_value(cleaner.repair_record(dict(r)))
                for r in mapped]
    kept, merged, conflicts = cleaner.dedup(repaired)
    # kept-separate evidence: same paper+indicator+substance, different conditions
    cond_groups = {}
    for r in kept:
        k = (cleaner.paper_key(r), norm_key(r.get("indicator", "")),
             norm_key(r.get("substance", "")))
        cond_groups.setdefault(k, set()).add(norm_key(r.get("condition", "")))
    kept_separate = sum(1 for s in cond_groups.values() if len(s) > 1)
    for r in kept:
        r["qc_flags"] = ";".join(sorted(cleaner.flags.get(r.get("record_id", ""), [])))
    quality = {
        "input_sha256": digest, "rules_version": cfg.get("rules_version", ""),
        "rows_in": len(mapped), "rows_out": len(kept),
        "completeness_before": before_completeness,
        "completeness_after": completeness(kept, cfg.get("canonical_fields", []), cfg.get("missing_tokens", [""])),
        "defects_before": before_defects,
        "defects_after": defect_counts(kept, cfg),
        "changes_total": len(cleaner.changes),
        "duplicates_merged": merged,
        "value_conflicts": conflicts,
        "kept_separate_condition_groups": kept_separate,
        "unmapped": {k: sorted(set(v)) for k, v in cleaner.unmapped.items()},
        "pending_total": len(cleaner.pending),
        "pending_by_type": {t: sum(1 for p in cleaner.pending if p["type"] == t)
                            for t in sorted({p["type"] for p in cleaner.pending})},
    }
    return kept, cleaner.changes, quality, cleaner.pending


OUT_FIELDS = ["record_id", "source_paper", "source_location", "doi",
              "doi_original", "title", "authors", "authors_original",
              "first_author_surname", "year", "journal", "substance",
              "indicator", "value", "value_type", "uncertainty",
              "censor_bound", "censor_direction", "unit", "value_original",
              "unit_original", "condition", "extraction_tool", "qc_flags"]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=["profile", "clean"])
    ap.add_argument("--input", required=True)
    ap.add_argument("--config", required=True)
    ap.add_argument("--outdir", default=".")
    args = ap.parse_args()
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8"))
    rows, headers, digest = read_csv(Path(args.input))
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if args.mode == "profile":
        prof = run_profile(rows, headers, cfg, digest)
        (outdir / "profile.json").write_text(
            json.dumps(prof, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
        print(f"profile: rows={prof['rows']} defects={prof['defects']}")
        return 0
    kept, changes, quality, pending = run_clean(rows, headers, cfg, digest)
    extra = sorted({k for r in kept for k in r} - set(OUT_FIELDS))
    fields = OUT_FIELDS + extra
    with open(outdir / "cleaned_records.csv", "w", newline="",
              encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in kept:
            w.writerow({f: r.get(f, "") for f in fields})
    for name, payload in (("changes.json", changes),
                          ("quality.json", quality),
                          ("pending.json", pending)):
        (outdir / name).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    print(f"clean: rows {quality['rows_in']}->{quality['rows_out']} "
          f"changes={quality['changes_total']} "
          f"merged={len(quality['duplicates_merged'])} "
          f"conflicts={len(quality['value_conflicts'])} "
          f"pending={quality['pending_total']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
