---
name: multi-database-search
description: Plan and execute a reproducible multi-database literature search — decompose the question into concept blocks, translate one master strategy into each database's own syntax (field tags, truncation, proximity, controlled vocabulary) with every translation loss stated, choose databases by coverage complementarity, log every execution (database, date, exact query, hits), normalize fields across sources, deduplicate with explainable match keys, merge duplicates field-by-field with provenance, and report coverage (unique contributions, saturation, systematic field gaps) plus a re-runnable search report. Use when a question must be searched across several databases and the result must be one auditable, non-duplicated record set rather than several pasted exports.
---

# Multi-Database Search — 多数据库联合检索

## Principle

A multi-database search is done right when three things hold: the
results from different databases merge into one non-duplicated,
field-complete record set; every merged field traces back to its
source database and original response; and whatever was NOT covered
— a database that failed, a field no source supplied, a syntax
feature that could not be translated — is stated explicitly instead
of being silently swallowed. Copying one query string into every
database and concatenating the exports satisfies none of these.

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the search
  materials the case provides (database responses/exports, query
  definitions, reference lists, PDFs). Read the actual files; never
  infer record content, hit counts, or coverage from labels.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus the search artifacts: the translated
  queries, the execution log, the merged record set
  (`merged_result.json`), and a human-readable search report
  (`search_report.md`).
- Write a provisional `result.json` early (honest partial state:
  question decomposed, databases chosen, queries translated,
  execution pending or partial), then improve incrementally within
  budget (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Never fabricate database contents, hit counts, DOIs, or records.
  If live database access is unavailable in the runtime, deliver
  the full strategy, translation table, and execution-ready
  queries, and say plainly that execution is pending — an honest
  "not yet executed" beats invented results. When the case
  supplies actual database responses (e.g. Crossref / Europe PMC /
  publisher payloads), treat those as the execution evidence and
  merge them; do not claim live coverage beyond them.
- The bundled `multi_db_search.py` (Python 3, standard library
  only) implements query translation, field normalization, dedup,
  merge, and coverage reporting deterministically. Use it for the
  mechanical passes; you own database selection, vocabulary
  mapping judgment, and arbitration of flagged pairs.

## Step 1 — Decompose the question into concept blocks

1. Restate the research question in one sentence and pick a
   framework (PICO for intervention questions, PEO/SPIDER for
   qualitative/exposure questions, or plain facets otherwise).
   Each facet becomes one **concept block**.
2. For each block, collect: free-text synonyms (including
   spelling variants — glycemic/glycaemic — abbreviations, and
   former names), truncation stems where word families matter
   (`diabet*` for diabetes/diabetic), phrase forms, and
   controlled-vocabulary terms per thesaurus (MeSH for
   MEDLINE/PubMed, Emtree for Embase/Scopus-indexed content,
   others as the chosen databases require).
3. Decide block combination (normally AND across blocks, OR
   within). Put exclusion concepts in their own block and prefer
   post-hoc screening over `NOT` unless the exclusion is
   unambiguous — `NOT mice` also removes human studies that
   mention a mouse model in passing.
4. Record limits explicitly (date range, language, publication
   types) with a reason for each; limits are part of the strategy
   and are reported, not hidden.
5. Freeze this as the query spec JSON consumed by
   `multi_db_search.py translate` (see `sample/query_spec.json`).
   Any later change is a strategy revision: log it with its
   reason and re-run translation.

## Step 2 — Choose databases by coverage complementarity

Choose the database set for what each uniquely covers, not from
habit. State, per database, the coverage reason in one line:

| Database family | Typical unique contribution |
|---|---|
| PubMed / MEDLINE | Biomedical core, MeSH indexing, ahead-of-print |
| Embase (via Scopus/Embase.com) | Drug/device literature, Emtree, European journals, conference abstracts |
| Scopus | Broad multidisciplinary + conference proceedings, citation data |
| Web of Science | Curated journal set, cited-reference searching |
| Europe PMC | Preprints, full-text links, life-science open access |
| Crossref / publisher APIs | DOI metadata of record, early online versions |
| Domain/regional bases (CNKI, Wanfang, PsycINFO, CINAHL, IEEE…) | Language, discipline, or document-type coverage the general bases miss |

Rules:

- At least two databases with genuinely different indexing
  policies for any question where recall matters; more when the
  question spans disciplines, languages, or grey literature.
- Name the blind spot of the chosen set in the report ("no
  Chinese-language base searched; CNKI-only journals will be
  missed") — a named gap is a result, a silent gap is a defect.
- Respect access and quota reality: subscription-only databases
  you cannot actually query are listed as *planned, not
  executed*, with the reason. Never report them as searched.

## Step 3 — Translate the strategy per database, losses stated

Run `multi_db_search.py translate` to render the spec into each
syntax family (PubMed, Scopus, Web of Science, Europe PMC /
generic fielded Boolean; extend the family table for other
databases the case requires). Translation is not copy-paste; the
families differ in ways that change recall and precision:

| Feature | PubMed | Scopus | Web of Science | Europe PMC / generic |
|---|---|---|---|---|
| Field restriction | `[tiab]`, `[Mesh]` | `TITLE-ABS-KEY()`, `INDEXTERMS()` | `TS=()`, `TI=()` | `TITLE_ABS:""` |
| Truncation | `*` (≥4 stem chars; disables automatic term mapping for that term) | `*`, `?` single-char | `*`, `?`, `$` | `*` |
| Proximity | `"a b"[tiab:~N]` (two-word phrases only) | `W/N`, `PRE/N` | `NEAR/N`, `SAME` | usually none → degrade to AND |
| Controlled vocabulary | MeSH, explodes by default | Emtree via INDEXTERMS | none (free text + Keywords Plus) | none equivalent |
| Date/language/type limits | `[dp]`, `[la]`, `[pt]` | `PUBYEAR`, `LANGUAGE()`, `DOCTYPE()` codes | `PY=`, `LA=`, `DT=` | `FIRST_PDATE:[]`, `LANG:`, `PUB_TYPE:` |

For every database, the translation output lists **losses**
(features that could not be expressed: a thesaurus with no
equivalent field, proximity degraded to AND, a wildcard dropped)
and **notes** (side effects: truncation disabling term mapping,
DOCTYPE code systems differing from PubMed publication types).
Carry these into the search report verbatim. A translation with
an unlisted loss is a silent strategy change.

Sanity-check each translated query before execution: balanced
parentheses, block count preserved, no term accidentally dropped,
limits applied once. Where a database offers a "search details /
translation" view, compare its interpretation with the intended
blocks.

## Step 4 — Execute and log (or state execution pending)

For each database actually queried, append one execution-log row:

`database | date (and time zone) | exact query string as run | hits reported by the database | records exported | export format | pagination/rate-limit handling | operator notes`

- Export the full result set, not the first page; if a cap
  (export limit, API quota, timeout) truncates it, log the cap
  and the missing range — partial retrieval is reported as
  partial.
- Save raw exports untouched under `/app/work/raw/<database>/`.
  All later processing reads these files; the raw response is
  the provenance anchor for every field.
- A database that errors, times out, or refuses access gets a
  log row saying so, with the error. It is never dropped from
  the report (Step 7, failure degradation).
- If no live access exists in the runtime and the case supplies
  no responses, stop here honestly: deliver spec + translations
  + log template with every row marked `execution pending`, and
  say so in `result.json` status. Do not invent hit counts.

## Step 5 — Normalize fields across sources

Map every export onto one canonical schema before any comparison:
`title, authors[{surname, initials}], journal, year, doi, pmid,
abstract, type, volume, pages, status`. The script's
`FIELD_MAPS` encodes the per-source mapping (PubMed `pmid/title`,
Scopus `dc:title`/`prism:doi`/`prism:coverDate`, Europe PMC
`authorString`/`pubYear`, Crossref `container-title`/`issued`, …).
Normalization rules:

- **DOI**: strip resolver prefixes (`https://doi.org/`, `doi:`),
  lowercase. `10.2337/DC21-1697` and `https://doi.org/10.2337/dc21-1697`
  are the same identifier.
- **Title key**: Unicode-fold (accents stripped), lowercase,
  punctuation → space. Used for matching only; the display title
  keeps its original form.
- **Authors**: parse all shapes (`"Beck D., Bergenstal R.W."`,
  `"Wright EE"`, structured last/fore lists) into
  surname + initials; match on surname + first initial.
- **Journal**: keep the fullest name; abbreviations are variants
  to reconcile at merge time, not distinct journals.
- **Year**: extract the 4-digit year; online-first vs issue-year
  spreads are expected and handled as conflicts (Step 6), not
  errors.
- **Type**: map source vocabularies onto one list (Scopus
  `ar`/`Article`, PubMed `journal article` → `article`;
  `cp` → `conference`; preprint servers → `preprint`).
- **Missing vs unknown**: a field absent from a source record is
  `missing in <source>`; a field no source supplies is
  `missing everywhere`. Absence of a retraction/status flag
  means "no flag reported", not "verified clean" — say which.
- Unmapped source fields are preserved under `extra`, never
  discarded silently. Unparseable records are listed by ID with
  the parse problem.

## Step 6 — Deduplicate and merge with provenance

Run `multi_db_search.py merge` on the raw exports. Duplicate
detection is explainable and ordered:

1. identical normalized DOI;
2. identical PMID;
3. identical normalized title + same first author (+ year
   within 1 when both known) — catches preprint/published pairs
   and re-exports under different identifiers;
4. near-identical title (Jaccard ≥ 0.92) + same first author +
   year within 1.

Guard: identical/similar titles with **different first authors**
are kept separate and flagged — same-title distinct works exist,
and a false merge destroys a real record. Every pair decision
(duplicate or kept-separate) is written to the audit trail with
its reason; flagged pairs are your arbitration queue. Adjudicate
only with evidence in the records themselves; unresolved pairs
stay separate with the flag visible.

Merging a duplicate cluster is field-by-field, with provenance
(which member record supplied each field) and explicit conflicts:

- title: longest (most complete) form; variants listed;
- authors: longest list;
- journal: journal of record (longest full name); a preprint
  server name never beats the journal;
- year: modal value; in a preprint/published pair the published
  year is primary and the spread is listed;
- DOI/PMID: published version's identifier primary; multiple
  distinct identifiers flag a suspected version pair — cite the
  version of record;
- abstract: longest available (a field missing in one source is
  often present in another — that is the point of merging);
- type: published type primary over `preprint`;
- status: a retraction flag from any source propagates to the
  merged record. Retracted records are kept and flagged, never
  silently dropped and never silently cleaned.

The merged set is a **candidate set**, not an inclusion set:
off-scope records that a database returned stay visible with
their provenance for the screening step; relevance decisions
belong to screening, and deleting them here would falsify the
search record.

## Step 7 — Coverage analysis and failure degradation

Report, from the merge output:

- per database: records retrieved, clusters contributed to,
  **unique clusters** (papers only that database found) — the
  empirical justification for having searched it;
- pairwise overlaps between databases;
- saturation: cumulative distinct papers as databases are added
  (state that this is order-dependent; judge a database by its
  unique contribution, not by its position);
- systematic field gaps: fields present in <50% of a source's
  records (e.g. PMID weak in Scopus, volume/pages weak in
  Europe PMC) — these predict which merged fields will need
  another source or manual completion;
- the blind-spot statement from Step 2, updated with what
  actually happened.

Failure degradation is explicit, never silent:

| Failure | Required handling |
|---|---|
| Database unavailable / timeout / access refused | Log row with error; coverage section states the gap and which unique coverage was likely lost; status = partial |
| Rate limit / quota exhausted mid-export | Export what was retrieved, log the truncation point, mark counts as lower bounds |
| Field renamed / schema drift in an export | Map what maps; list unmapped fields; affected merged fields flagged, not guessed |
| Identifier conflicts (two DOIs, DOI vs PMID mismatch) | Cluster flagged as version pair or arbitration item; both identifiers retained |
| Encoding damage (mojibake titles) | Title key still computed on folded text; damaged display forms listed for manual repair |
| Retracted / corrected records | Status flag propagated; record retained and marked in every output |
| Zero hits in a database | Reported as zero with the exact query — a zero is evidence about the strategy, not a reason to quietly loosen it |

## Step 8 — The reproducible search report

Deliver `search_report.md` (the script generates it; you review
and complete the judgment sections) containing: research
question; concept blocks with synonyms and vocabulary terms;
database selection rationale and blind spots; the exact
translated query per database with losses/notes; the execution
log; normalization and dedup rules as applied; the merged
record set with per-field provenance and conflicts; coverage
analysis; failure/gap statements; and re-run instructions.
Another researcher with the same database access must be able to
re-run the search from this report alone and obtain a comparable
set (allowing for database updates since the logged dates).

`result.json` carries `case_id`, every output_contract field,
the merged records (or their artifact path per contract), the
execution log, coverage summary, dedup audit trail, run status
(completed/partial with named limits), and uncertainties.
Relevance screening/ranking, if the case asks for it, is layered
on the merged set with per-record reasons — never by deleting
records from the search record.

## Configuration

All knobs live in two places: the query spec JSON (blocks,
synonyms, truncation flags, controlled vocabulary per thesaurus,
proximity pairs, exclusion blocks, limits) consumed by
`translate`, and the script's `FIELD_MAPS` / `TYPE_MAP` /
match thresholds (title Jaccard 0.92, year window 1) consumed by
`merge`. Changing the question means writing a new spec;
changing a database's export format means extending its field
map. `sample/` is a worked example: one PICO spec translated to
four syntax families, and 11 records in three native schemas
(PubMed, Scopus, Europe PMC) merging to 8 distinct papers with
planted DOI duplicates, a preprint/published pair, a retracted
record, and a Scopus-only conference paper (see `self-test.md`).

## Hard rules

- No fabricated records, hit counts, identifiers, or coverage.
  Execution pending is stated, never papered over.
- No silent translation loss, no silent database failure, no
  silent record drop: every gap appears in the report.
- Every merged field traces to a member record; every dedup
  decision carries its reason.
- Same inputs → byte-identical outputs (deterministic script);
  strategy changes are versioned in the log.
- The merged set is the search record; screening decisions are
  layered on top, never by deleting from it.
