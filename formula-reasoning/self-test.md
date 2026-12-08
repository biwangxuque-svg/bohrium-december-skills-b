# Self-test — formula-reasoning

All outputs below are real runs of `formula_check.py` (Python 3,
stdlib only) on the bundled samples, executed 2026-12-08. Full JSON
reports were saved during the test run (`out-*.json`); the load-
bearing lines are reproduced verbatim here.

## Sample 1 — consistent formula (should PASS)

Input `sample-consistent.json`: `E_k = ½·m·v²` as a JSON expression
tree, units `E_k:J, m:kg, v:m/s`, two test points (a worked example
and the `v=0` boundary).

```
$ python3 formula_check.py sample-consistent.json
"latex_from_tree": "E_k = 0.5 \\cdot m \\cdot {v}^{2}",
"overall_dimensions": "M L^2 T^-2",
"dimension_problems": [],
numeric: m=2, v=3 -> computed=9.0 claimed=9.0 verdict=match
numeric: m=5, v=0 -> computed=0.0 claimed=0.0 verdict=match
"verdict": "PASS"
```

The numeric trace records every intermediate node value
(`/eq[1]/mul[2]/pow` = 9.0 for `v²`, `/eq[1]` = 9.0 for the full
product), so the recomputation can itself be re-walked node by node.

## Sample 2 — planted dimensional error + wrong claimed value (should FAIL both checks)

Input `sample-flawed.json`: `E_k = m·v` (the square dropped), same
units, claimed value 9.0 at m=2, v=3.

```
$ python3 formula_check.py sample-flawed.json
"latex_from_tree": "E_k = m \\cdot v",
"dimension_problems": [
  {"kind": "dimension_mismatch_equation", "path": "/",
   "lhs_dims": "M L^2 T^-2", "rhs_dims": "M L T^-1",
   "note": "both sides of an equation must share one dimension"}],
numeric: computed=6.0 claimed=9.0 rel_diff=0.3333 verdict=MISMATCH
"verdict": "PROBLEMS FOUND"
```

Both planted defects are caught independently: the dimensional
check fires even before any numbers are substituted, and the
numeric check reports computed 6.0 against claimed 9.0 with the
relative difference. Neither check "repairs" the formula.

## Sample 3 — MathML input, publisher-XML shape (Reynolds number)

Input `sample-formulas.xml` (MathML with source ids, `mfrac`,
juxtaposed factors) + `sample-units.json` + `sample-tests.json`:

```
$ python3 formula_check.py --mathml-file sample-formulas.xml \
    --formula-id eq-reynolds --units sample-units.json --tests sample-tests.json
"latex_from_tree": "Re = \\frac{ρ \\cdot v \\cdot L}{μ}",
"overall_dimensions": "dimensionless",
symbols: ρ=M L^-3, v=L T^-1, L=L, μ=M L^-1 T^-1 (from "Pa*s"), Re=dimensionless
numeric: rho=998, v=0.5, L=0.1, mu=0.001 -> computed=49900.00000000001 claimed=49900.0 verdict=match
"parse_notes": ["juxtaposition read as implicit multiplication", ...]
"verdict": "PASS"
```

The fraction structure, Greek symbols, and the compound unit `Pa*s`
all survive parsing; the implicit-multiplication reading of
juxtaposition is recorded as a parse note rather than applied
silently.

## Sample 4 — MathML summation with subscripts (arithmetic mean)

```
$ python3 formula_check.py --mathml-file sample-formulas.xml \
    --formula-id eq-mean --units sample-units.json
"latex_from_tree": "x_avg = \\frac{\\sum_{i=1}^{n} x_i}{n}",
"overall_dimensions": "L",
"parse_notes": ["subscript preserved in symbol name: x_avg",
                "subscript preserved in symbol name: x_i",
                "juxtaposition read as implicit multiplication",
                "summation body bound to the following factor(s)"]
"verdict": "PASS"
```

Subscripts are preserved inside symbol names (`x_i`, `x_avg` — never
flattened to `xi`), the summation bounds `i=1..n` are recovered from
`munderover`, and the summation body binding is noted.

## Sample 5 — edge case: symbol with no unit and no value (honest unknown)

Input `sample-edge.json`: `y = k·x`, units given for `y` and `x`
only, test point without a value for `k`.

```
"problems": [
  {"kind": "symbol_without_unit", "symbol": "k", "path": "/eq[1]/mul[0]",
   "note": "no unit supplied; dimension unknown, not guessed"},
  {"kind": "evaluation_failure", "label": "k has no value either",
   "error": "\"no value supplied for symbol 'k'\""}],
k entry: {"count": 1, "unit": null, "dims": "unknown — not supplied"}
numeric: cannot evaluate
"verdict": "PROBLEMS FOUND"
```

The audit degrades honestly: `k` is inventoried with its location,
its dimension is reported unknown, and the numeric check states why
it cannot run — no unit or value is invented.

## Audit excerpts (how the skill writes up Sample 2)

> **Formula `sample-flawed-eq2`** — Transcription: `E_k = m \cdot v`
> (tree and LaTeX agree; no ambiguous glyphs). Plain language: the
> document defines kinetic energy as mass times speed. Dimensional
> check: **mismatch** — LHS `M L^2 T^-2` (joule) vs RHS `M L T^-1`
> (momentum); as written the equation equates energy with momentum.
> Numeric check: at the document's own values (m=2 kg, v=3 m/s) the
> formula gives 6.0, not the claimed 9.0 (relative difference
> 33%). Verdict: **problems found** — two independent failures.
> Hypotheses (marked as such, not applied): a dropped square on
> `v` and a dropped factor ½ would explain both the dimension and
> the number; confirming that requires the document's derivation,
> which is not in the supplied material.

> **Missing-formula branch (illustrative)**: the supplied snapshot
> contains aggregate metrics but no formula representation and no
> per-item data. Stated metrics were checked for internal
> consistency; the requested derivation/recomputation is reported
> as `insufficient_evidence` — reconstructing a formula from the
> aggregates would fabricate the object under audit.

## Reproduce

```
cd formula-reasoning
python3 formula_check.py sample-consistent.json
python3 formula_check.py sample-flawed.json
python3 formula_check.py --mathml-file sample-formulas.xml --formula-id eq-reynolds --units sample-units.json --tests sample-tests.json
python3 formula_check.py --mathml-file sample-formulas.xml --formula-id eq-mean --units sample-units.json
python3 formula_check.py sample-edge.json
```

Exit code 0 means the audit ran (problems are reported as data);
exit code 2 means the input could not be parsed at all.
