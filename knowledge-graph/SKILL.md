---
name: literature-knowledge-graph
description: Build a queryable, evidence-anchored knowledge graph from one or more research papers — entities and typed relations are extracted only where the text supports them, every node and edge carries a source anchor (source_id, paragraph/section locator, short quote), aliases are merged with recorded basis rather than silently, stated relations are kept separate from inferred ones, and the graph ships as JSON plus a triple CSV and a key-paths summary, validated by a checker script and exercised with at least three executed queries. Use when research material must become a graph a reviewer can trace back to the papers, answer questions from, and extend with new papers without renumbering.
---

# Literature Knowledge Graph — 文献知识图谱构建

## Runtime contract (read first)

- Inputs live under `/input/` (`case.json`, `task.md`, plus the
  material files they reference — e.g. `corpus-manifest.json`,
  `material.json`, `primary-material.json`,
  `secondary-material.json`, publisher XML). Read the actual
  files; never infer content from file names or labels. When
  a manifest lists several papers, each paper keeps its own
  identity: the root DOI/title/authors belong to the paper
  they name and are never copied onto another paper.
- Work under `/app/work/`. Deliver under `/app/output/`:
  - `result.json` — `case_id` + every field the case's
    `output_contract` requires + `status`, `evidence`,
    `uncertainties`
  - `graph.json` — the graph (schema below), the source of truth
  - `triples.csv` — one row per relation (subject, relation,
    object, basis, anchor)
  - `graph-summary.md` — readable summary: scope, entity and
    relation counts by type, key paths, merge and conflict
    records, the executed queries with results
  - a rendered preview (`graph.png`/`.pdf`, e.g. via graphviz
    or Mermaid) when rendering tools are available; if not,
    say so in `status` — the JSON/CSV are the deliverable
- Write a provisional `result.json` early (case_id + contract
  fields + status), then improve. A partial result must name
  its limits. **Never fabricate entities, relations, page
  numbers or data the material does not contain.** When the
  material gives paragraph IDs (e.g. JATS), anchor to those;
  do not invent PDF page numbers for a package that has none.

## The contract

1. **Every entity is anchored.** Each entity carries at least
   one anchor `{source_id, locator, quote}` — paper ID,
   paragraph/section/table locator, and a short verbatim
   fragment showing the entity in context — or it does not
   enter the graph. Concepts the model merely knows about
   the field are not entities.
2. **Every relation is typed, directed and anchored.**
   Relations come from the closed set below; direction and
   applicability conditions follow the text. Co-occurrence
   in a paragraph is not a relation.
3. **Stated and inferred never mix.** A relation the text
   asserts is `basis: "stated"` with anchors. A relation the
   graph-builder deduces (transitivity, cross-paper analogy)
   is `basis: "inferred"`, flagged as such everywhere it
   appears, and never used as evidence for further stated
   relations.
4. **Merges are recorded, never silent.** Alias/abbreviation
   merges keep an alias record and a `merge_basis` (the
   textual evidence that two names denote one object).
   Same generic term in two papers ≠ same sample, model
   instance, dataset or experimental condition: such pairs
   are merge *candidates* requiring explicit basis, and
   conflicting candidates stay separate with the conflict
   recorded.
5. **Claims keep their conditions.** A claim entity carries
   its numbers, units, sample and conditions in its own
   fields; a claim stripped of its conditions is a defect.
   Numbers from different papers are never averaged or
   fused into one conclusion.
6. **The graph is checkable and queryable.** `graph_check.py`
   validates structure mechanically; at least three real
   queries are executed against the built graph and reported
   with their result subgraphs and anchors.

## Entity types (closed set)

- `concept` — theoretical constructs, phenomena, variables
- `method` — methods, algorithms, protocols, instruments-as-used
- `material` — materials, compounds, samples, specimens
- `dataset` — datasets, corpora, benchmarks-as-data
- `metric` — metrics, measures, evaluation criteria
- `claim` — a result or assertion the paper makes, with its
  conditions and numbers attached
- `task` — research tasks/problems addressed
- `author` / `institution` — people and organizations, only
  when the task or text makes them relevant (authorship,
  affiliation, prior-work attribution)
- `paper` — a source document node (one per input paper)

Distinguish author-stated content from cited others' content:
a claim attributed to prior work gets a `cites` relation to
that work and is not presented as this paper's own result.

## Relation types (closed set)

- `uses` — method/paper uses a material, dataset or method
- `improves` — X improves metric Y (direction: improver →
  metric; keep the comparison baseline in `conditions`)
- `outperforms` — X outperforms Z on a metric (baseline in
  `conditions`; never state without the metric)
- `measures` — metric/claim measures a concept or property
- `contradicts` — two claims/results disagree (keep both)
- `supports` — evidence/claim supports another claim
- `part_of` — component → whole
- `derived_from` — X derived/built from Y
- `cites` — paper/claim cites prior work or data
- `authored_by` — paper → author; `affiliated_with` —
  author → institution
- `addresses` — paper/method addresses a task
- `same_as_candidate` — cross-source identity *candidate*
  (always `inferred`, never a merge by itself)

Direction sanity: `improves`/`outperforms` run from the
agent of improvement to the metric/baseline; `part_of` runs
component → whole; `derived_from` runs derived → origin.
When the text leaves direction ambiguous, record it in
`uncertainties` instead of guessing.

## Procedure

### Step 1 — Fix the graph's job and inventory the corpus

From `task.md`, `case.json` and the manifest, record: the
research theme/question the graph must answer, the papers
in scope (each with its own `source_id`, DOI, title,
authors — never cross-copied), the entity/relation types
the task requires, and any named queries. List each paper's
structural headings into `source_headings` (per source) for
the later coverage check.

### Step 2 — Extract entities with anchors

Read each paper fully before extracting. For every candidate
entity record: `id` (stable, e.g. `e001`), `name` (the
paper's own wording), `type`, `anchors` (≥1), and — for
claims — `conditions` (sample, setting, baseline) and
`values` (numbers with units, verbatim). Skip decorative
mentions. A name that appears only in a reference list is a
`cites` target at most, not a first-class entity, unless
the task asks for citation structure.

### Step 3 — Normalize and align (with records)

- Collect surface forms: full name, abbreviation, case
  variants, synonyms — each becomes an `aliases` entry with
  its own anchor.
- Merge two surface forms into one entity only with a
  `merge_basis`: an explicit textual warrant (e.g. "X
  (hereafter Y)", identical defining description, same
  cited source). Record the merge in `merges[]` with both
  anchors. No basis → keep separate entities linked by
  `same_as_candidate` (inferred).
- Cross-paper alignment is stricter: generic method/material
  terms shared across papers are candidates, not identities.
  Different samples, model instances, datasets or conditions
  block merging even under identical names; record the
  blocking reason in `conflicts[]`.
- Homonyms (same name, different objects) stay separate;
  disambiguate names with a qualifier, e.g.
  `attention (mechanism)` vs `attention (cognitive)`.

### Step 4 — Extract relations with anchors

Add a relation only where a sentence, table or figure
caption supports it: `{from, to, type, basis, anchors,
conditions}`. Review-style restatements ("X et al. showed…")
are `cites` + attributed claim, not direct evidence.
Comparisons need their metric and baseline; causal wording
is preserved verbatim in `conditions` and never upgraded
from correlation. Inferred relations (transitive closure,
cross-paper analogy) are added only if the task benefits,
always `basis: "inferred"` with a one-line `inference_note`.

### Step 5 — Graph-level QA

- Run `python3 graph_check.py graph.json`. Resolve every
  flag or explain it in `uncertainties`; attach the real
  checker output to the evidence record.
- Coverage: walk `source_headings` per paper — every
  heading's substance should be reachable from some entity
  anchor; uncovered headings gain entities or are listed as
  deliberately excluded with reason.
- Orphans: entities with no relations are either connected
  with a supported relation, kept with a stated reason
  (e.g. defined-but-unused term), or removed.
- Direction pass: re-read each `improves`/`outperforms`/
  `part_of`/`derived_from` edge against its anchor quote.
- Conflict pass: contradictory claims across (or within)
  papers become `contradicts` edges with both anchors;
  the graph records, never adjudicates.

### Step 6 — Execute queries

Run at least three real queries against the graph and
report each with its result subgraph and supporting
anchors. Default query set (adapt to the task):
1. **Neighborhood** — all entities related to a named
   method/material, with relation types and anchors.
2. **Path** — shortest stated-relation path between two
   named entities (e.g. method → metric → claim), or an
   honest "no stated path; inferred path via …".
3. **Evidence audit** — all claims about a named metric,
   grouped by paper, showing conditions side by side
   (never fused).
A query with no result is reported as such, with the
nearest matches named — "查不到" is a valid, honest answer.

### Step 7 — Export and finish

1. `graph.json` (schema below) — source of truth.
2. `triples.csv` — subject_id, subject, relation, object_id,
   object, basis, source_id, locator (one row per relation;
   inferred rows visibly marked).
3. `graph-summary.md` — scope, counts by type, key paths
   (the load-bearing chains a reader should see first),
   merges, conflicts, query results, excluded material.
4. Preview render if a renderer is available.
5. `result.json`: `case_id`, all `output_contract` fields,
   `status` （成功/部分完成/无法判断/失败 with reason),
   `evidence` (checker output + anchor scheme + query log),
   `uncertainties` (unresolved candidates, ambiguous
   directions, material gaps).

### Incremental update (when new papers arrive)

Existing entity IDs never change. New surface forms go
through Step 3 against the existing graph: merge (with
basis, appended to `merges[]`), candidate-link, or new
entity with a fresh ID. Relations that conflict with
existing ones are added as `contradicts`, never overwritten.
Record every change in `change_log[]` (added / merged /
conflicted, with anchors) so the update is auditable.

## Graph schema

```json
{
  "title": "graph title",
  "theme": "the question the graph answers",
  "sources": [
    {"source_id": "paper-1", "doi": "10.xxxx/…", "title": "…",
     "authors": ["…"], "source_headings": ["Introduction", "Methods"]}
  ],
  "entities": [
    {"id": "e001", "name": "…", "type": "method",
     "aliases": [{"name": "…", "anchors": [{"source_id": "paper-1",
        "locator": "p-012", "quote": "…"}]}],
     "anchors": [{"source_id": "paper-1", "locator": "p-012",
        "quote": "short verbatim fragment"}]},
    {"id": "e010", "name": "…", "type": "claim",
     "conditions": "n=120, baseline = …",
     "values": [{"metric": "accuracy", "value": "0.92", "unit": ""}],
     "anchors": [{"source_id": "paper-1", "locator": "Table 2",
        "quote": "…"}]}
  ],
  "relations": [
    {"from": "e001", "to": "e010", "type": "supports",
     "basis": "stated",
     "anchors": [{"source_id": "paper-1", "locator": "p-034",
        "quote": "…"}],
     "conditions": ""}
  ],
  "merges": [
    {"into": "e001", "merged_names": ["…", "…"],
     "merge_basis": "text defines Y as abbreviation of X",
     "anchors": [{"source_id": "paper-1", "locator": "p-012",
        "quote": "…"}]}
  ],
  "conflicts": [
    {"between": ["e010", "e021"], "kind": "contradictory-claims",
     "note": "different samples; not merged"}
  ],
  "queries": [
    {"question": "…", "result": "…", "anchors": []}
  ],
  "change_log": []
}
```

Anchors: `locator` is whatever the material actually
provides — JATS paragraph ID, section, table/figure number,
or page when a real PDF page exists. Never convert one
locator scheme into another (a paragraph ID is not a page).

## Failure handling

- Paper unreadable/missing → build the graph from what is
  readable, mark 部分完成， name the gap per source.
- Formulas/subscripts linearized in extracted text → verify
  affected entity names against the publisher XML when
  provided; flag names that could not be verified.
- Entity explosion → raise the extraction bar to
  load-bearing entities (those participating in relations
  or claims), list dropped candidates in the summary.
- Query with no stated path → report no-result honestly;
  offer the inferred path labelled as inferred.
- Checker unavailable → run Step 5 manually and say so in
  `evidence`. Never claim a check that did not happen.

## Configuration

Adaptable per run, recorded in `result.json`: entity/relation
type subsets required by the task, whether inferred relations
are included, query set, export set, label language (match
material). Configuration may narrow scope but never relaxes
anchoring (Steps 2–4) or the merge-basis rule (Step 3).
