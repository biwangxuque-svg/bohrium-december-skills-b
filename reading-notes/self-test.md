# Self-test — reading-annotation-knowledge

All sample material is constructed for this test and labeled as
such; it is not a real paper and not a formal case answer.

## Sample

- `sample/sources/paper-a.txt`, `sample/sources/paper-b.txt` —
  two short constructed source texts about "catalyst X" with
  deliberately opposite yield directions (batch vs flow).
- `sample/annotations.json` — 3 annotations (2 highlights,
  1 margin note) with a color legend (yellow = key claim,
  pink = doubt / to verify).
- `sample/notes.json` — 7 notes, 2 documents, 2 open
  questions, with four planted defects:
  - `n004` — claim with **no anchor** (scale-up recommendation).
  - `n005` — link to nonexistent note `n999` (**dangling link**).
  - `n006` — anchor quote "catalyst X doubles the yield to 82%"
    **does not occur** in the source text.
  - `n007` — 826-char, 7-sentence body packing several ideas
    (**non-atomic**).
  - `n001` × `n002` — genuine contradiction pair (batch yield
    up vs flow yield down), already linked `contradicts`.

## Real run 1 — full sample

```
$ python3 notes_check.py sample/notes.json --sources sample/sources \
    --annotations sample/annotations.json \
    --out sample/report.json --digest sample/digest.md
EXIT:1
```

Counts: documents 2, notes 7, links 3, questions open 2/2,
errors 4, warnings 3, contradiction candidates 2,
quote checks performed.

Errors (all planted defects caught, no false positives):

- `[missing_field] n004: required field 'anchors' missing/empty`
- `[unanchored] n004: note has no anchor`
- `[dangling_link] n005: link target 'n999' does not exist`
- `[quote_not_found] n006: quote not found in source text of paper-a`

Warnings:

- `[atomicity_length] n007: body is 826 chars (> 600)`
- `[atomicity_multi_claim] n007: body has 7 sentences`
- `[contradiction_candidate] n002 × n007 … UNLINKED`
  (n007's "supports catalyst X" vs n002's decrease wording —
  a true heuristic hit on a summary note; the agent
  adjudicates, the script only surfaces it)

Contradiction candidates:

- `n001 × n002` (shared: catalysis, catalyst X, yield;
  polarity increases/raises vs decreases/lowers) —
  `already_linked_contradicts: true`, correctly not warned.
- `n002 × n007` — unlinked, warned as above.

Full output: `sample/report.json`; digest: `sample/digest.md`
(open questions q001/q002, index by topic/entity/document).

## Real run 2 — clean subset

`sample/notes-clean.json` = n001, n002, n003 + q001 only:

```
EXIT:0 — errors 0, warnings 0, quote checks performed
contradiction_candidates: 1 (n001 × n002, already linked)
```

All three anchor quotes verified against the source texts;
the margin-note annotation a002 resolves; the `about` link
to document paper-a resolves. Outputs:
`sample/report-clean.json`, `sample/digest-clean.md`.

## Real run 3 — determinism and failure paths

- Re-running run 1 produces byte-identical stdout
  (`diff` clean).
- Non-JSON input → `input unreadable`, exit 2, no fabricated
  report.
- Without `--sources`: quote checks are reported as
  `skipped (no --sources)` and the quote_not_found error
  disappears (errors 3 instead of 4) — the checker never
  claims a check it did not run.

## What the script does not check (by design)

- Semantic fidelity of paraphrases (a paraphrase can pass all
  mechanical checks and still distort meaning); SKILL.md
  Step 3/4 require the agent to re-read anchors against
  quotes, and `origin: inference` notes are labeled, not
  auto-judged.
- Contradiction detection is a polarity heuristic over shared
  topics/entities: it surfaces candidates for adjudication,
  it does not decide that two notes truly contradict.
- PDF annotation extraction itself (rect→text mapping, OCR)
  happens in the agent's Step 2 with runtime tools; the
  script validates the resulting records, including
  quote-occurrence against extracted source text.
