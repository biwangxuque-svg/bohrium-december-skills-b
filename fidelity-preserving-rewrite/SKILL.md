---
name: fidelity-preserving-rewrite
description: Rewrite AI-flavored scientific or technical prose so it reads naturally while preserving every fact, number, negation, condition and evidence link exactly. Produces paragraph-by-paragraph replacement text plus a fidelity checklist that maps each original claim to its rewritten form. Use when text must sound human-written without changing what it asserts.
---

# Fidelity-Preserving Rewrite — 保真改写

## The contract

Two promises, in this order:

1. **Fidelity is absolute.** Facts, technical meanings, numbers,
   units, negations, conditions, modality (may/must/planned/
   verified), stage order, and evidence-to-claim links survive
   the rewrite unchanged. A rewrite that improves style by
   altering a claim has failed, however fluent it reads.
2. **Expression genuinely improves.** Remove the mechanical
   tells of generated text and fit the register to the scene
   (report, paper, proposal), without touching promise 1.

## Step 1 — Claim inventory (before rewriting a word)

Read the source paragraph by paragraph. For each paragraph,
list its load-bearing claims:

- quantities: numbers, units, ranges, thresholds, dates;
- polarity: negations and negative results ("未观察到",
  "no significant difference");
- modality & status: concept vs planned vs to-be-verified vs
  frozen acceptance value vs verified result — status words are
  claims, not decoration;
- conditions: "仅当…", "在…条件下", stage order and
  dependencies;
- evidence links: which citation/data supports which claim;
- scope limits: sample, population, applicability boundaries.

This inventory is the fidelity baseline. Paragraphs that are
already clear and accurate may be kept verbatim — say so and
give the reason (rewriting good text for its own sake risks
fidelity for no gain).

## Step 2 — Rewrite for expression

Target the tells, keep the claims:

- **Empty framing**: "值得注意的是", "综上所述" openers that
  add no information → delete or replace with the actual point.
- **Mechanical parallelism**: forced three-part lists and
  symmetrical clauses where the content is not parallel →
  restructure to match the real logic (sequence, contrast,
  cause).
- **Hollow intensifiers & vague quantifiers**: "显著提升"
  without a number, "广泛应用" without scope → either attach
  the source's own number/scope or state plainly; never invent
  a number to fill the gap.
- **Nominalization stacks**: "实现了对…的优化" → verb form
  "优化了…".
- **Connector overuse**: 因此/然而/此外 chains → keep only
  where the logical relation is real; let sentence order carry
  the rest.
- **Uniform sentence rhythm**: vary length naturally; short
  sentences for results, longer for method detail.
- **Register fit**: feasibility reports keep decision-oriented
  clarity (what is concept, what is to verify, what is frozen);
  papers keep measured academic tone. Match the document's
  scene, not a generic "human" voice.

Rewrite paragraph by paragraph so each replacement maps 1:1 to
its source paragraph. Do not merge, split, reorder, or drop
paragraphs unless the task explicitly allows restructuring —
and then record the mapping.

## Step 3 — Fidelity checklist (the deliverable that proves it)

For every paragraph, produce a checklist row:

| # | Original claim (short) | Rewritten form | Preserved? |
|---|---|---|---|

Check each inventory item: number identical, unit identical,
negation intact, modality/status intact, condition intact,
evidence link intact, scope intact. Any item that cannot be
preserved while improving expression → keep the original
wording for that item and note why. Fidelity wins ties.

Also run the reverse check: every claim in the rewrite must
trace to the source. New claims, strengthened claims, or
dropped caveats are defects — remove or restore.

## Step 4 — Deliver

- Replacement text, paragraph by paragraph, ready to paste in
  place of the original (same paragraph count and order unless
  restructuring was authorized and mapped).
- The fidelity checklist covering all load-bearing claims.
- A short note listing: paragraphs kept verbatim and why;
  any place where expression was left imperfect to protect
  fidelity; uncertainties (ambiguous source wording, missing
  evidence) flagged rather than silently resolved.
- result.json per contract: case_id, result, evidence (source
  locations / checklist), status, uncertainties.

## Hard rules

- Never change a number, unit, threshold, date, or named
  entity. Copy them character-for-character.
- Never flip polarity: a negative result stays negative, a
  limitation stays a limitation.
- Never upgrade status: "拟验证" does not become "已验证";
  "概念方案" does not become a committed design; acceptance
  values pending freeze stay pending.
- Never drop a condition or widen a scope.
- Never add evidence, citations, or results the source lacks.
- When source wording is ambiguous, preserve the ambiguity or
  flag it — do not resolve it by guessing.

## Bundled resources

- `fidelity-checklist.template.md` — checklist table template
  with the six preservation checks per claim.
- `self-test.md` — worked example: AI-flavored feasibility
  paragraph rewritten with full claim mapping, including one
  paragraph deliberately kept verbatim.
