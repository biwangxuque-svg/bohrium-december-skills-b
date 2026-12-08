#!/usr/bin/env python3
"""formula_check.py — structural formula audit for the formula-reasoning skill.

Stdlib only. Three jobs, all mechanical and reproducible:

1. Parse a formula into an expression tree, from either
   - a JSON expression tree (format defined below), or
   - a MathML fragment (the publisher-XML form: mfrac / msup / msub /
     msubsup / msqrt / mroot / munderover / mi / mn / mo ...).
2. Inventory every symbol in the tree (with occurrence count) so a symbol
   table can be built against the document's own definitions.
3. Check dimensional consistency against a unit table, and numerically
   evaluate the expression at supplied test points, comparing against
   values the document claims.

JSON expression tree format (each node is an object with "op"):
  {"op":"num","value":2.5}
  {"op":"sym","name":"v"}
  {"op":"add"|"sub"|"mul"|"div","args":[A,B]}        (add/mul accept n args)
  {"op":"pow","args":[base, exponent]}
  {"op":"sqrt","args":[A]}  {"op":"neg","args":[A]}
  {"op":"func","name":"exp"|"log"|"ln"|"sin"|"cos"|"tan"|"abs","args":[A]}
  {"op":"sum","var":"i","from":EXPR,"to":EXPR,"body":EXPR}
  {"op":"eq","args":[LHS,RHS]}                        (top-level equation)

Unit table format: {"v": "m/s", "m": "kg", "E": "J", ...}
Units are parsed into dimension vectors over the SI base dimensions
[M, L, T, I, K, N, J] (mass, length, time, current, temperature,
amount, luminous intensity). Derived units: J, W, N(newton), Pa, Hz,
C, V, ohm, dimensionless "1" or "-". Compound forms "kg*m^2/s^2",
"m/s", "1/s" are parsed. Unknown units are reported, never guessed.

Input file format (JSON):
{
  "formula_id": "eq-3",
  "latex_claimed": "E = \\tfrac{1}{2} m v^2",        (optional, echoed)
  "tree": {...},                                     (or "mathml": "<math>...")
  "units": {"E":"J","m":"kg","v":"m/s"},
  "test_points": [{"values":{"m":2.0,"v":3.0}, "claimed":9.0, "label":"..."}],
  "tolerance": 1e-6                                  (relative, optional)
}

Output: a JSON report on stdout (or --out FILE) with symbol inventory,
dimension verdict per node path, numeric checks with intermediate values,
and every problem found. Exit code 0 = audit ran (problems are data, not
crashes); 2 = input could not be parsed at all.

Usage:
  python3 formula_check.py case.json [--out report.json]
  python3 formula_check.py --mathml-file formulas.xml --formula-id eq-3 \
      --units units.json --tests tests.json
"""

import argparse
import json
import math
import sys
import xml.etree.ElementTree as ET

# --------------------------------------------------------------------------
# Dimensions: vector over [M, L, T, I, K, N, J]
# --------------------------------------------------------------------------
BASE = ["M", "L", "T", "I", "K", "N", "J"]
DERIVED = {
    "J":    {"M": 1, "L": 2, "T": -2},          # joule
    "W":    {"M": 1, "L": 2, "T": -3},          # watt
    "N":    {"M": 1, "L": 1, "T": -2},          # newton
    "Pa":   {"M": 1, "L": -1, "T": -2},         # pascal
    "Hz":   {"T": -1},                          # hertz
    "C":    {"I": 1, "T": 1},                   # coulomb
    "V":    {"M": 1, "L": 2, "T": -3, "I": -1}, # volt
    "ohm":  {"M": 1, "L": 2, "T": -3, "I": -2},
    "kg":   {"M": 1}, "g": {"M": 1},
    "m":    {"L": 1}, "cm": {"L": 1}, "mm": {"L": 1}, "km": {"L": 1},
    "s":    {"T": 1}, "min": {"T": 1}, "h": {"T": 1},
    "A":    {"I": 1}, "K": {"K": 1}, "mol": {"N": 1}, "cd": {"J": 1},
    "1":    {}, "-": {}, "": {}, "dimensionless": {},
}
# scale factors to SI base (only used for numeric unit conversion notes)
SCALE = {"g": 1e-3, "cm": 1e-2, "mm": 1e-3, "km": 1e3, "min": 60.0, "h": 3600.0}


def parse_unit(unit):
    """Return (dim_vector dict, scale, error). dim_vector omits zeros."""
    if unit is None:
        return None, None, "no unit given"
    unit = unit.strip()
    if unit in DERIVED:
        return dict(DERIVED[unit]), SCALE.get(unit, 1.0), None
    # compound: a*b/c^2 style
    vec, scale = {}, 1.0
    # split keeping separators
    parts, cur, sign = [], "", 1
    tokens = []
    i = 0
    s = unit.replace("·", "*").replace(" ", "")
    while i < len(s):
        c = s[i]
        if c in "*/":
            tokens.append((cur, sign)); cur = ""
            sign = 1 if c == "*" else -1
        else:
            cur += c
        i += 1
    tokens.append((cur, sign))
    for tok, sgn in tokens:
        if not tok:
            return None, None, f"malformed unit '{unit}'"
        if "^" in tok:
            name, _, exp = tok.partition("^")
            try:
                e = int(exp)
            except ValueError:
                return None, None, f"bad exponent in unit '{unit}'"
        else:
            name, e = tok, 1
        if name not in DERIVED:
            return None, None, f"unknown unit '{name}' in '{unit}'"
        for d, p in DERIVED[name].items():
            vec[d] = vec.get(d, 0) + sgn * e * p
        scale *= SCALE.get(name, 1.0) ** (sgn * e)
    vec = {d: p for d, p in vec.items() if p != 0}
    return vec, scale, None


def dim_str(vec):
    if vec is None:
        return "unknown"
    if not vec:
        return "dimensionless"
    return " ".join(f"{d}^{vec[d]}" if vec[d] != 1 else d for d in BASE if d in vec)


def dim_add(a, b, sign=1):
    if a is None or b is None:
        return None
    out = dict(a)
    for d, p in b.items():
        out[d] = out.get(d, 0) + sign * p
    return {d: p for d, p in out.items() if p != 0}


def dim_scale(a, k):
    if a is None:
        return None
    return {d: p * k for d, p in a.items() if p * k != 0}


# --------------------------------------------------------------------------
# Expression tree helpers
# --------------------------------------------------------------------------
def walk(node, path=""):
    """Yield (node, path) for every node."""
    yield node, path
    op = node.get("op")
    if op in ("add", "sub", "mul", "div", "pow", "eq"):
        for i, a in enumerate(node.get("args", [])):
            yield from walk(a, f"{path}/{op}[{i}]")
    elif op in ("sqrt", "neg", "func"):
        for i, a in enumerate(node.get("args", [])):
            yield from walk(a, f"{path}/{op}[{i}]")
    elif op == "sum":
        yield from walk(node["from"], f"{path}/sum.from")
        yield from walk(node["to"], f"{path}/sum.to")
        yield from walk(node["body"], f"{path}/sum.body")


def inventory(tree):
    inv = {}
    for node, path in walk(tree):
        if node.get("op") == "sym":
            e = inv.setdefault(node["name"], {"count": 0, "paths": []})
            e["count"] += 1
            e["paths"].append(path or "/")
    return inv


# --------------------------------------------------------------------------
# Dimensional check
# --------------------------------------------------------------------------
def check_dims(node, units, problems, path=""):
    """Return dim vector of node, or None if undeterminable."""
    op = node.get("op")
    if op == "num":
        return {}
    if op == "sym":
        name = node["name"]
        if name not in units:
            problems.append({"kind": "symbol_without_unit", "symbol": name,
                             "path": path or "/",
                             "note": "no unit supplied; dimension unknown, not guessed"})
            return None
        vec, _, err = parse_unit(units[name])
        if err:
            problems.append({"kind": "unit_parse_error", "symbol": name,
                             "unit": units[name], "error": err, "path": path or "/"})
            return None
        return vec
    if op == "neg":
        return check_dims(node["args"][0], units, problems, f"{path}/neg[0]")
    if op in ("add", "sub"):
        dims = [check_dims(a, units, problems, f"{path}/{op}[{i}]")
                for i, a in enumerate(node["args"])]
        known = [d for d in dims if d is not None]
        if known and any(d != known[0] for d in known[1:]):
            problems.append({"kind": "dimension_mismatch_add",
                             "path": path or "/",
                             "dims": [dim_str(d) for d in dims],
                             "note": "terms added/subtracted must share one dimension"})
            return None
        return known[0] if known else None
    if op == "mul":
        out = {}
        for i, a in enumerate(node["args"]):
            d = check_dims(a, units, problems, f"{path}/mul[{i}]")
            out = dim_add(out, d) if d is not None else None
            if out is None:
                break
        return out
    if op == "div":
        a = check_dims(node["args"][0], units, problems, f"{path}/div[0]")
        b = check_dims(node["args"][1], units, problems, f"{path}/div[1]")
        return dim_add(a, b, sign=-1)
    if op == "pow":
        base_d = check_dims(node["args"][0], units, problems, f"{path}/pow[0]")
        exp_node = node["args"][1]
        exp_d = check_dims(exp_node, units, problems, f"{path}/pow[1]")
        if exp_d not in (None, {}):
            problems.append({"kind": "dimensioned_exponent", "path": path or "/",
                             "dims": dim_str(exp_d),
                             "note": "exponent must be dimensionless"})
        if exp_node.get("op") == "num":
            e = exp_node["value"]
            if float(e).is_integer():
                return dim_scale(base_d, int(e))
            # fractional power: dims must divide evenly to stay integral
            if base_d is not None and all((p * e) == int(p * e) for p in base_d.values()):
                return {d: int(p * e) for d, p in base_d.items() if int(p * e) != 0}
            problems.append({"kind": "fractional_power_dims", "path": path or "/",
                             "note": "fractional power of a dimensioned quantity; "
                                     "resulting dimensions are fractional"})
            return None
        problems.append({"kind": "symbolic_exponent", "path": path or "/",
                         "note": "exponent is not a literal number; result dimension "
                                 "depends on its value and cannot be fixed statically"})
        return None
    if op == "sqrt":
        d = check_dims(node["args"][0], units, problems, f"{path}/sqrt[0]")
        if d is None:
            return None
        if all(p % 2 == 0 for p in d.values()):
            return {k: p // 2 for k, p in d.items() if p // 2 != 0}
        problems.append({"kind": "sqrt_odd_dims", "path": path or "/",
                         "dims": dim_str(d),
                         "note": "square root of odd-powered dimensions"})
        return None
    if op == "func":
        d = check_dims(node["args"][0], units, problems, f"{path}/func[0]")
        name = node.get("name")
        if name in ("exp", "log", "ln", "sin", "cos", "tan") and d not in (None, {}):
            problems.append({"kind": "dimensioned_function_argument",
                             "function": name, "path": path or "/",
                             "dims": dim_str(d),
                             "note": f"{name}() argument must be dimensionless"})
        return {} if name in ("exp", "log", "ln", "sin", "cos", "tan") else d
    if op == "sum":
        lo = check_dims(node["from"], units, problems, f"{path}/sum.from")
        hi = check_dims(node["to"], units, problems, f"{path}/sum.to")
        if lo not in (None, {}) or hi not in (None, {}):
            problems.append({"kind": "dimensioned_sum_bound", "path": path or "/",
                             "note": "summation bounds must be dimensionless integers"})
        sub_units = dict(units)
        sub_units.setdefault(node["var"], "1")
        return check_dims(node["body"], sub_units, problems, f"{path}/sum.body")
    if op == "eq":
        lhs = check_dims(node["args"][0], units, problems, f"{path}/eq[0]")
        rhs = check_dims(node["args"][1], units, problems, f"{path}/eq[1]")
        if lhs is not None and rhs is not None and lhs != rhs:
            problems.append({"kind": "dimension_mismatch_equation",
                             "path": path or "/",
                             "lhs_dims": dim_str(lhs), "rhs_dims": dim_str(rhs),
                             "note": "both sides of an equation must share one dimension"})
        return lhs if lhs is not None else rhs
    problems.append({"kind": "unknown_op", "op": op, "path": path or "/"})
    return None


# --------------------------------------------------------------------------
# Numeric evaluation
# --------------------------------------------------------------------------
FUNCS = {"exp": math.exp, "log": math.log10, "ln": math.log,
         "sin": math.sin, "cos": math.cos, "tan": math.tan, "abs": abs}


def evaluate(node, values, trace=None, path=""):
    op = node.get("op")
    if op == "num":
        v = float(node["value"])
    elif op == "sym":
        name = node["name"]
        if name not in values:
            raise KeyError(f"no value supplied for symbol '{name}'")
        v = float(values[name])
    elif op == "add":
        v = sum(evaluate(a, values, trace, f"{path}/add[{i}]")
                for i, a in enumerate(node["args"]))
    elif op == "sub":
        v = evaluate(node["args"][0], values, trace, f"{path}/sub[0]") - \
            evaluate(node["args"][1], values, trace, f"{path}/sub[1]")
    elif op == "mul":
        v = 1.0
        for i, a in enumerate(node["args"]):
            v *= evaluate(a, values, trace, f"{path}/mul[{i}]")
    elif op == "div":
        den = evaluate(node["args"][1], values, trace, f"{path}/div[1]")
        if den == 0:
            raise ZeroDivisionError(f"division by zero at {path or '/'}")
        v = evaluate(node["args"][0], values, trace, f"{path}/div[0]") / den
    elif op == "pow":
        v = evaluate(node["args"][0], values, trace, f"{path}/pow[0]") ** \
            evaluate(node["args"][1], values, trace, f"{path}/pow[1]")
    elif op == "sqrt":
        x = evaluate(node["args"][0], values, trace, f"{path}/sqrt[0]")
        if x < 0:
            raise ValueError(f"sqrt of negative value {x} at {path or '/'}")
        v = math.sqrt(x)
    elif op == "neg":
        v = -evaluate(node["args"][0], values, trace, f"{path}/neg[0]")
    elif op == "func":
        name = node["name"]
        if name not in FUNCS:
            raise ValueError(f"unsupported function '{name}'")
        v = FUNCS[name](evaluate(node["args"][0], values, trace, f"{path}/func[0]"))
    elif op == "sum":
        lo = int(evaluate(node["from"], values, trace, f"{path}/sum.from"))
        hi = int(evaluate(node["to"], values, trace, f"{path}/sum.to"))
        if hi - lo > 100000:
            raise ValueError("summation range too large to evaluate directly")
        v = 0.0
        for k in range(lo, hi + 1):
            sub = dict(values); sub[node["var"]] = float(k)
            v += evaluate(node["body"], sub, None, f"{path}/sum.body")
    elif op == "eq":
        # numeric check evaluates the RHS; LHS symbol gets the computed value
        v = evaluate(node["args"][1], values, trace, f"{path}/eq[1]")
    else:
        raise ValueError(f"unknown op '{op}'")
    if trace is not None:
        trace.append({"path": path or "/", "op": op, "value": v})
    return v


# --------------------------------------------------------------------------
# LaTeX emission (structure-preserving, for transcription cross-check)
# --------------------------------------------------------------------------
def to_latex(node):
    op = node.get("op")
    if op == "num":
        v = node["value"]
        return str(int(v)) if float(v).is_integer() else str(v)
    if op == "sym":
        return node["name"]
    if op == "add":
        return " + ".join(to_latex(a) for a in node["args"])
    if op == "sub":
        return f"{to_latex(node['args'][0])} - {to_latex(node['args'][1])}"
    if op == "mul":
        return " \\cdot ".join(to_latex(a) for a in node["args"])
    if op == "div":
        return f"\\frac{{{to_latex(node['args'][0])}}}{{{to_latex(node['args'][1])}}}"
    if op == "pow":
        return f"{{{to_latex(node['args'][0])}}}^{{{to_latex(node['args'][1])}}}"
    if op == "sqrt":
        return f"\\sqrt{{{to_latex(node['args'][0])}}}"
    if op == "neg":
        return f"-{to_latex(node['args'][0])}"
    if op == "func":
        return f"\\{node['name']}\\left({to_latex(node['args'][0])}\\right)"
    if op == "sum":
        return (f"\\sum_{{{node['var']}={to_latex(node['from'])}}}"
                f"^{{{to_latex(node['to'])}}} {to_latex(node['body'])}")
    if op == "eq":
        return f"{to_latex(node['args'][0])} = {to_latex(node['args'][1])}"
    return "?"


# --------------------------------------------------------------------------
# MathML -> expression tree (publisher XML subset)
# --------------------------------------------------------------------------
def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _children(el):
    return [c for c in el if isinstance(c.tag, str)]


def mathml_to_tree(el, notes):
    """Convert a MathML element to a tree node. Ambiguities are recorded
    in `notes`, never silently resolved."""
    tag = _local(el.tag)
    kids = _children(el)
    if tag in ("math", "mrow", "mstyle", "mpadded", "semantics"):
        if tag == "semantics" and kids:
            return mathml_to_tree(kids[0], notes)
        return _sequence_to_tree(kids, notes)
    if tag == "mi":
        return {"op": "sym", "name": (el.text or "").strip()}
    if tag == "mn":
        try:
            return {"op": "num", "value": float((el.text or "").strip())}
        except ValueError:
            notes.append(f"unparseable number '{el.text}' kept as symbol")
            return {"op": "sym", "name": (el.text or "").strip()}
    if tag == "mfrac" and len(kids) == 2:
        return {"op": "div", "args": [mathml_to_tree(kids[0], notes),
                                      mathml_to_tree(kids[1], notes)]}
    if tag == "msup" and len(kids) == 2:
        return {"op": "pow", "args": [mathml_to_tree(kids[0], notes),
                                      mathml_to_tree(kids[1], notes)]}
    if tag == "msub" and len(kids) == 2:
        base = mathml_to_tree(kids[0], notes)
        sub = mathml_to_tree(kids[1], notes)
        name = base.get("name", "?") if base.get("op") == "sym" else "?"
        subname = sub.get("name", to_latex(sub)) if sub.get("op") == "sym" else to_latex(sub)
        notes.append(f"subscript preserved in symbol name: {name}_{subname}")
        return {"op": "sym", "name": f"{name}_{subname}"}
    if tag == "msubsup" and len(kids) == 3:
        base = mathml_to_tree(kids[0], notes)
        sub = mathml_to_tree(kids[1], notes)
        sup = mathml_to_tree(kids[2], notes)
        if base.get("op") == "sym":
            subname = sub.get("name", to_latex(sub)) if sub.get("op") == "sym" else to_latex(sub)
            base = {"op": "sym", "name": f"{base['name']}_{subname}"}
            notes.append(f"subscript+superscript: {base['name']} raised to power")
        return {"op": "pow", "args": [base, sup]}
    if tag == "msqrt":
        return {"op": "sqrt", "args": [_sequence_to_tree(kids, notes)]}
    if tag == "mroot" and len(kids) == 2:
        idx = mathml_to_tree(kids[1], notes)
        if idx.get("op") == "num" and idx["value"] != 0:
            return {"op": "pow", "args": [mathml_to_tree(kids[0], notes),
                                          {"op": "num", "value": 1.0 / idx["value"]}]}
        notes.append("mroot with non-literal index kept as symbolic power")
        return {"op": "pow", "args": [mathml_to_tree(kids[0], notes), idx]}
    if tag == "munderover" and len(kids) == 3:
        head = kids[0]
        if _local(head.tag) == "mo" and (head.text or "").strip() in ("∑", "Σ"):
            under = mathml_to_tree(kids[1], notes)
            # under is typically "i=1" as mrow; recover var and lower bound
            var, lo = "i", {"op": "num", "value": 1}
            if isinstance(under, dict) and under.get("op") == "eq":
                lhs = under["args"][0]
                if lhs.get("op") == "sym":
                    var = lhs["name"]
                lo = under["args"][1]
            return {"op": "sum", "var": var, "from": lo,
                    "to": mathml_to_tree(kids[2], notes),
                    "body": {"op": "sym", "name": "_BODY_"}}
        notes.append("munderover with non-sum head: kept as base symbol with note")
        return mathml_to_tree(head, notes)
    if tag == "mo":
        notes.append(f"bare operator '{(el.text or '').strip()}' in sequence position")
        return {"op": "sym", "name": (el.text or "").strip()}
    if tag in ("mtext", "mspace"):
        return None
    notes.append(f"unsupported MathML element <{tag}> skipped with note")
    return None


def _sequence_to_tree(kids, notes):
    """Fold a MathML sequence: operators + - = × · / bind left-to-right;
    juxtaposition is implicit multiplication (recorded as a note)."""
    items = []
    pending_op = None
    for kid in kids:
        tag = _local(kid.tag)
        if tag == "mo":
            t = (kid.text or "").strip()
            if t in ("+", "-", "=", "×", "·", "*", "/", "−"):
                pending_op = t
                continue
            if t in ("(", "[", "{", ")", "]", "}"):
                continue  # grouping only; tree structure already encodes it
            notes.append(f"unhandled operator '{t}' treated as juxtaposition")
            pending_op = "*"
            continue
        node = mathml_to_tree(kid, notes)
        if node is None:
            continue
        if not items:
            items.append(node)
        else:
            op = pending_op or "*"
            if pending_op is None:
                notes.append("juxtaposition read as implicit multiplication")
            prev = items.pop()
            if op == "+":
                items.append({"op": "add", "args": [prev, node]})
            elif op in ("-", "−"):
                items.append({"op": "sub", "args": [prev, node]})
            elif op == "=":
                items.append({"op": "eq", "args": [prev, node]})
            elif op == "/":
                items.append({"op": "div", "args": [prev, node]})
            else:
                items.append({"op": "mul", "args": [prev, node]})
        pending_op = None
    if not items:
        return {"op": "num", "value": 0}
    # patch sum placeholder bodies: a sum node followed by factors absorbs them
    return _patch_sum_bodies(items[0], notes)


def _patch_sum_bodies(node, notes):
    if not isinstance(node, dict):
        return node
    if node.get("op") == "mul" and node["args"] and node["args"][0].get("op") == "sum" \
            and node["args"][0]["body"].get("name") == "_BODY_":
        s = node["args"][0]
        rest = node["args"][1:]
        s["body"] = rest[0] if len(rest) == 1 else {"op": "mul", "args": rest}
        notes.append("summation body bound to the following factor(s)")
        return s
    for k, v in node.items():
        if isinstance(v, dict):
            node[k] = _patch_sum_bodies(v, notes)
        elif isinstance(v, list):
            node[k] = [_patch_sum_bodies(x, notes) for x in v]
    return node


def load_mathml_formulas(path):
    """Return {formula_id: (tree, notes)} from a MathML/XML file. Each
    top-level <math> (or element carrying an id with a math descendant)
    becomes one formula; source ids are preserved as keys."""
    tree = ET.parse(path)
    root = tree.getroot()
    out = {}
    maths = [el for el in root.iter() if _local(el.tag) == "math"]
    if not maths and _local(root.tag) == "math":
        maths = [root]
    for i, m in enumerate(maths):
        fid = m.get("id") or m.get("{http://www.w3.org/XML/1998/namespace}id") \
            or f"math-{i+1}"
        notes = []
        out[fid] = (mathml_to_tree(m, notes), notes)
    return out


# --------------------------------------------------------------------------
# Audit driver
# --------------------------------------------------------------------------
def audit(case):
    problems = []
    notes = []
    if "tree" in case:
        tree = case["tree"]
    elif "mathml" in case:
        el = ET.fromstring(case["mathml"])
        tree = mathml_to_tree(el, notes)
    else:
        raise ValueError("case has neither 'tree' nor 'mathml'")
    units = case.get("units", {})
    inv = inventory(tree)
    unit_report = {}
    for name in inv:
        if name in units:
            vec, scale, err = parse_unit(units[name])
            unit_report[name] = {"unit": units[name],
                                 "dims": dim_str(vec) if not err else f"ERROR: {err}",
                                 "si_scale": scale}
        else:
            unit_report[name] = {"unit": None, "dims": "unknown — not supplied"}
    overall = check_dims(tree, units, problems)
    numeric = []
    tol = float(case.get("tolerance", 1e-6))
    for tp in case.get("test_points", []):
        entry = {"label": tp.get("label", ""), "values": tp["values"],
                 "claimed": tp.get("claimed")}
        trace = []
        try:
            got = evaluate(tree, tp["values"], trace)
            entry["computed"] = got
            entry["intermediates"] = trace
            if tp.get("claimed") is not None:
                c = float(tp["claimed"])
                denom = max(abs(c), 1e-300)
                entry["abs_diff"] = abs(got - c)
                entry["rel_diff"] = abs(got - c) / denom
                entry["verdict"] = "match" if entry["rel_diff"] <= tol else "MISMATCH"
                if entry["verdict"] == "MISMATCH":
                    problems.append({"kind": "numeric_mismatch",
                                     "label": entry["label"],
                                     "computed": got, "claimed": c,
                                     "rel_diff": entry["rel_diff"]})
            else:
                entry["verdict"] = "computed (no claimed value to compare)"
        except (KeyError, ValueError, ZeroDivisionError, OverflowError) as e:
            entry["verdict"] = "cannot evaluate"
            entry["error"] = str(e)
            problems.append({"kind": "evaluation_failure",
                             "label": entry["label"], "error": str(e)})
        numeric.append(entry)
    return {
        "formula_id": case.get("formula_id", ""),
        "latex_from_tree": to_latex(tree),
        "latex_claimed": case.get("latex_claimed"),
        "symbol_inventory": {k: {"count": v["count"], "paths": v["paths"],
                                 **unit_report[k]} for k, v in sorted(inv.items())},
        "overall_dimensions": dim_str(overall),
        "dimension_problems": [p for p in problems if p["kind"] != "numeric_mismatch"
                               and p["kind"] != "evaluation_failure"],
        "numeric_checks": numeric,
        "problems": problems,
        "parse_notes": notes,
        "verdict": "PASS" if not problems else "PROBLEMS FOUND",
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("case", nargs="?", help="case JSON file")
    ap.add_argument("--mathml-file", help="MathML/XML file with <math> formulas")
    ap.add_argument("--formula-id", help="which formula id to audit from --mathml-file")
    ap.add_argument("--units", help="JSON file: symbol -> unit")
    ap.add_argument("--tests", help="JSON file: list of test points")
    ap.add_argument("--out", help="write report JSON here instead of stdout")
    args = ap.parse_args()
    try:
        if args.mathml_file:
            formulas = load_mathml_formulas(args.mathml_file)
            if args.formula_id:
                if args.formula_id not in formulas:
                    print(f"formula id '{args.formula_id}' not found; available: "
                          f"{sorted(formulas)}", file=sys.stderr)
                    return 2
                chosen = {args.formula_id: formulas[args.formula_id]}
            else:
                chosen = formulas
            units = json.load(open(args.units)) if args.units else {}
            tests = json.load(open(args.tests)) if args.tests else []
            reports = []
            for fid, (tree, notes) in chosen.items():
                r = audit({"formula_id": fid, "tree": tree, "units": units,
                           "test_points": tests})
                r["parse_notes"] = notes + r["parse_notes"]
                reports.append(r)
            report = reports[0] if len(reports) == 1 else {"formulas": reports}
        else:
            if not args.case:
                ap.error("give a case JSON file or --mathml-file")
            report = audit(json.load(open(args.case)))
    except (ValueError, ET.ParseError, KeyError) as e:
        print(f"input could not be parsed: {e}", file=sys.stderr)
        return 2
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        open(args.out, "w").write(text + "\n")
        print(f"report written to {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
