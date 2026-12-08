# Formula audit report — <formula id> (<locator>)

## Transcription

- LaTeX: `<LaTeX preserving sub/superscripts, bounds, brackets>`
- Tree: `<expression-tree JSON or MathML source id>`
- Ambiguities: `<glyph, alternatives, chosen reading + justification — or "none">`
- LaTeX ↔ tree cross-check: `<clean / divergence found and fixed>`

## What it says (plain language)

<One short paragraph: the quantity defined or related, each side in
words, the conditions under which the document claims it holds.
Claims no more than the checks below establish.>

## Symbol grounding

<Rows for this formula's symbols, or a reference to the symbol
table. Undefined symbols named explicitly.>

## Dimensional check

- Verdict: `<consistent / mismatch at <path>: LHS dims vs RHS dims / unknown: symbol X has no stated unit>`
- Script report: `<file reference; key lines quoted>`

## Derivation audit

| Step | From → To | Operation | Justification | Follows? |
|---|---|---|---|---|
| 1 | eq. (2) → line 2 | substitute eq. (3) for `F` | document, §3 | yes |
| 2 | line 2 → line 3 | drop second-order term | **gap: approximation not stated in document** | only under unstated assumption |

Derivation verdict: `<sound / sound under stated assumptions / gap at step k / does not follow at step k>`

## Numeric verification

| Test point (source) | Computed | Claimed | Rel. diff | Verdict |
|---|---|---|---|---|
| m=2 kg, v=3 m/s (worked example, §4) | 9.0 | 9.0 | 0 | match |

- Tolerance used: `<relative, e.g. 1e-6>`
- Boundary checks: `<v=0 → 0, matches claim; …>`
- Not recomputable: `<what, and why — missing values / no formula representation>`

## Overall verdict and limits

- Verdict: `<verified / verified with gaps / problems found / insufficient_evidence>`
- Limits: `<illegible fragments, undefined symbols, missing data — and what a human would need to resolve each>`
