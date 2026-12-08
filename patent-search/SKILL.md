---
name: patent-and-technical-literature-search
description: Plan and execute a reproducible patent and technical-literature search — fix the search purpose first (prior-art/novelty, freedom-to-operate landscape, technology trend, competitor watch), decompose the technology into concepts mapped to IPC/CPC classes with justified symbols, build queries on keyword + classification + assignee/inventor axes, normalize patent numbers without conflating publication/application/grant numbers or priority/filing/publication dates, group records into families with the grouping basis and simple-vs-extended scope stated, report legal status only as an official register states it (unknown stays unknown), integrate papers/standards/reports alongside patents with source-type tags, grade every conclusion by evidence strength, and deliver a re-runnable search report. Use when a research or R&D question needs patent evidence that survives re-checking against official registers, not a keyword dump from a general search engine.
---

# Patent & Technical Literature Search — 专利与技术文献检索

## Principle

A patent search is done right when three things hold: every
number, family relation, and legal status in the result can be
re-checked against an official register and matches; the search
itself (sources, dates, exact queries, grouping rules) can be
re-run by someone else from the report alone; and everything the
evidence does NOT support — an unconfirmed status, an incomplete
family, a claim scope nobody read — is said out loud instead of
being smoothed over. Throwing keywords into a general search
engine and stitching web snippets into an answer satisfies none
of these: publication numbers get quoted as grant numbers,
priority dates as filing dates, keyword neighbours as family
members, and a years-old aggregator page as a legal-status
register.

This skill searches and describes. It does not draft patents,
judge infringement, conclude freedom-to-operate, assess patent
value, or replace a patent attorney. Where a case asks for such
a conclusion, deliver the landscape evidence and state the
boundary explicitly (Step 1).

## Runtime contract

- Inputs: `/input/case.json` and `task.md`, plus the patent /
  technical materials the case provides (record corpora, register
  extracts, facsimiles/PDFs, comparison papers). Read the actual
  files; never infer numbers, dates, statuses, or family
  relations from labels or file names. PDF facsimiles are read as
  given — OCR text is evidence with known failure modes (Step 5),
  not a clean transcript.
- Work under `/app/work`. Deliver under `/app/output/`:
  `result.json` carrying `case_id` and every field of the case
  output_contract, plus the search artifacts: the search
  strategy (purpose, concept/classification map, exact queries),
  the execution/source log, the normalized record set with
  family grouping (`families.json`), and a human-readable search
  report (`search_report.md`).
- Write a provisional `result.json` early (honest partial state:
  purpose fixed, concepts decomposed, sources inventoried,
  grouping pending), then improve incrementally within budget
  (64 requests / 900 s).
- Honest status always: completed / partial with named limits.
  Never fabricate patent numbers, dates, legal statuses, family
  memberships, or claim scopes. A status the materials do not
  state is `unknown`, never inferred from a grant date or a
  document's age. Observed links between records are reported as
  observed links, not as a complete family. When the runtime
  gives no live register access, the provided corpus is the
  execution evidence: search within it, say so, and list what a
  live register check would still need to confirm.
- The bundled `patent_search.py` (Python 3, standard library
  only) implements number normalization, exact-duplicate
  detection, family grouping with stated basis, jurisdiction /
  type / timeline / classification / keyword statistics, and the
  dedup + legal-status-conflict report deterministically. Use it
  for the mechanical passes; you own purpose definition,
  classification judgment, relevance calls, and arbitration of
  flagged groups.

## Step 1 — Fix the search purpose before touching a query

The same technology needs four different searches. Record the
purpose in the strategy; it decides recall/precision balance,
date logic, and what counts as a result:

| Purpose | Question it answers | Strategy consequences |
|---|---|---|
| Prior-art / novelty | What was already disclosed before a cutoff date? | Maximize recall; cutoff = priority/filing date of the reference invention; non-patent literature counts equally; no date floor without justification; every near miss is reported, not filtered away |
| Freedom-to-operate landscape | Whose rights might a planned product touch? | Jurisdiction-scoped (only where the product will be made/sold); focus on in-force or pending rights and their claim scope as written; expired/withdrawn documents are context, not clearance; output is a landscape description, **never** an FTO conclusion |
| Technology trend | How is a field evolving, and who is active? | Family-level counting (one invention counted once); time series by earliest priority year; assignee and classification distributions; breadth over depth |
| Competitor watch | What has a named assignee/inventor filed lately? | Assignee/inventor axis primary; date-windowed; new filings and status changes are the result; name variants and subsidiaries are part of the strategy |

Also record, before searching: the reference object (invention
description, seed patent numbers, or technology statement), the
jurisdictions in scope, the date logic (which date field, which
cutoff, and why), languages, and the explicit exclusions. If the
task asks for an infringement/FTO/validity conclusion, restate
the deliverable as landscape evidence + boundary note and say
so in `result.json` status — do not quietly upgrade description
into legal advice.

## Step 2 — Decompose concepts and map to IPC/CPC

1. Split the technology into concept blocks (core mechanism,
   application context, material/component, effect/problem
   solved). Per block collect: free-text terms (synonyms,
   spelling variants, abbreviations, former/trade names,
   translations for the jurisdictions in scope) and phrase forms.
2. Map each block to classification symbols (IPC and/or CPC)
   where a real class exists. Rules:
   - A symbol is used only with a one-line justification tying
     the class title/scope to the concept block ("H01M 10/0525 —
     Li-ion accumulators — matches the cell-chemistry block").
   - Never invent a symbol. If the materials or your verified
     knowledge do not supply a defensible symbol for a block,
     mark the block `classification: none justified` and search
     it by keywords only. A fabricated IPC symbol silently
     poisons every query built on it.
   - Record the level used (section / class / subclass / group)
     and why: broader for recall (novelty), narrower for
     precision (watch). Note IPC↔CPC divergence where the two
     schemes split differently; do not assume a 1:1 mapping.
   - Classification assigned by an office to a retrieved
     document is evidence about that document; classification
     you propose for searching is strategy. Keep the two apart
     in the report.
3. Decide block combination (normally AND across blocks, OR
   within). Classification usually enters as an OR-expanded
   block or an AND filter — state which, because the two give
   different recall. Exclusions (e.g. a neighbouring technology)
   go in their own block and are applied post-hoc where
   possible; a `NOT` on classification removes documents the
   office multi-classified, which is often exactly the
   interesting overlap.

## Step 3 — Build queries on three axes

Construct and record exact queries per source on three axes:

- **Keyword axis**: title/abstract/claims free text per concept
  block, with truncation and phrase forms as the source syntax
  allows. State field restriction (title only vs
  title+abstract+claims) — it changes recall by an order of
  magnitude.
- **Classification axis**: the justified IPC/CPC symbols from
  Step 2, at the recorded level, with the combination logic
  stated.
- **Party axis**: assignee and inventor names with variants
  (legal-entity suffixes, transliterations, former names,
  known subsidiaries for watch purposes). A party-axis query
  without variants under-retrieves; say which variants were
  included and which could not be verified.

Number-based retrieval (from a seed publication/application/
priority number) is a fourth, exact axis: normalize the number
(Step 5), retrieve the document, then expand via its family
links, citations, and classification — each expansion step
logged as its own query. Every query is recorded verbatim with
source, date, and hit count (Step 4 log); a query reconstructed
after the fact from memory is not a record.

## Step 4 — Sources, authorization tiers, and the execution log

Inventory every source before searching it, and tier it:

| Tier | Meaning | Handling |
|---|---|---|
| Green | Official registers / open corpora you are authorized to query and quote (e.g. national register extracts, provided case corpus) | Search, cite, retain raw responses |
| Yellow | Aggregators / secondary indexes / translated mirrors | Search for discovery; every number, family link, and status taken from a yellow source is flagged `secondary — register check pending` until confirmed on green |
| Red | Paywalled commercial databases without a licence, login-walled content, restricted enterprise data | Do not access, do not scrape around the wall, do not upload restricted data anywhere; list as `planned, not executed` with the capability loss stated |

Per source actually queried, append one execution-log row:
`source | tier | date (time zone) | exact query as run | hits
reported | records retrieved | retrieval cap / pagination
handling | notes`. Save raw responses untouched under
`/app/work/raw/<source>/` — they are the provenance anchor for
every extracted field. A source that errors, rate-limits, or
refuses access keeps its log row with the error; it never
disappears from the report. If the case provides a finite
corpus instead of live access, log the corpus as the source
(name, version/size as given, date received) and search within
it; coverage claims stop at the corpus boundary.

Capability degradation is explicit: if the only source for a
needed field (say, current legal status) is red-tier or absent,
the report states which conclusions are therefore unavailable
and downgrades the affected results' evidence grade (Step 9) —
it does not fill the gap from a yellow source while keeping
green-tier wording.

## Step 5 — Extract and normalize fields; numbers are not interchangeable

Map every retrieved record onto one canonical schema:
`publication_number, application_number, kind_code,
jurisdiction, title, abstract, inventors[], assignee,
priority_numbers[], priority_dates[], filing_date,
publication_date, grant_date, family_id, legal_status,
legal_status_date, ipc[], cpc[], keywords[], claims_excerpt,
source_db, source_record_id, source_type`.

Number and date discipline — the most common failure mode in
this domain:

- **Publication number ≠ application number ≠ grant number.**
  The kind code carries the distinction (e.g. CN `A` =
  published application, `B` = granted invention patent, `U` =
  utility model; US `A1` = published application, `B1/B2` =
  granted patent; WO `A1/A2` = PCT publication). Quote each
  number with its kind code and never present a publication
  number as a granted right.
- **Priority date ≠ filing date ≠ publication date ≠ grant
  date.** Each is a separate field with separate legal meaning;
  trend analysis uses earliest priority year, novelty cutoffs
  use the date logic fixed in Step 1, and no date is ever
  copied into another field's slot.
- Normalize numbers for matching only (strip spaces/punctuation,
  uppercase, parse jurisdiction + serial + kind code); display
  keeps the source form. The script's `normalize_number`
  implements this; a number that does not parse is flagged, not
  repaired by guessing.
- **OCR / facsimile caution**: text extracted from scanned
  facsimiles (including WO documents whose OCR may merge
  pages or neighbouring documents) is flagged
  `ocr-derived`. Where a document boundary inside merged OCR
  text is uncertain, say so and do not attribute text across
  the uncertain boundary. Field values read from OCR
  (especially numbers and dates) are marked for register
  confirmation.
- Missing vs unknown: a field absent from a source record is
  `missing in <source>`; a field no source supplies is
  `missing everywhere`. An absent legal-status field means
  "no status reported", never "in force".
- Unmapped source fields are preserved under `extra`;
  unparseable records are listed by ID with the parse problem.

## Step 6 — Group into families and deduplicate, basis stated

Two different operations, never conflated:

1. **Exact duplicates**: same normalized publication number
   (jurisdiction + serial + kind code) retrieved from more
   than one source. Merge field-by-field with provenance;
   conflicts (e.g. two sources stating different legal
   statuses) are listed, not averaged away.
2. **Family grouping**: distinct documents claiming the same
   invention. Grouping basis, in descending strength:
   - `family_id` — an explicit family identifier supplied by a
     source;
   - `priority` — shared priority number(s) (the simple-family
     criterion: same priority set);
   - `title_inventor` — normalized title + first inventor
     match when neither identifier exists. This basis is
     **provisional**: every such group is flagged for human
     confirmation and never presented as a verified family.
   Guard: identical/similar titles with different first
   inventors are kept separate and flagged — same-title
   distinct inventions exist, and a false family merge
   corrupts every downstream count.

State the family口径 used: **simple family** (identical
priority set) vs **extended family** (linked through any shared
priority, directly or transitively). The two give different
family sizes and different trend counts; a report that does not
name its口径 cannot be reproduced. Where the provided corpus
shows only some links, report "observed linkage within the
provided corpus" — a partial corpus cannot certify a complete
family, and absence of a link in the corpus is not evidence
that no family member exists.

Counting rule: for trend/landscape statistics, one family =
one invention (counted once, at its earliest priority date,
with member jurisdictions listed). For FTO-landscape and
status work, members are examined individually — family
members in different jurisdictions have different legal
statuses and **not** necessarily equal claim scope. Never
transfer a status or a claim reading from one member to
another.

Run `patent_search.py` for this step; it emits the grouping
with per-group basis, the dedup report (records in, exact
duplicates merged, families out, provisional groups flagged),
and the arbitration queue. Adjudicate flagged groups only with
evidence inside the records; unresolved groups stay split with
the flag visible.

## Step 7 — Legal status: report the register, or say unknown

- A legal status (granted / pending / withdrawn / rejected /
  lapsed / expired / revoked …) is reported only as a named
  source states it, with that source's tier, the status date
  if given, and the query date. Register (green) outranks
  aggregator (yellow); a yellow-only status is labelled
  `secondary, unconfirmed`.
- Status is time-stamped evidence, not a permanent property:
  state the as-of date and the known lag risk ("register
  extract dated X; events after X are not reflected").
- Conflicting statuses across sources are reported as a
  conflict with both values and sources; the script flags
  them. Never resolve a status conflict by picking the more
  convenient value.
- No status in the materials → `legal_status: unknown`. Do not
  infer lapse from age, grant from a `B` kind code alone
  without a status field (a granted patent can later lapse or
  be revoked), or validity from the absence of a challenge.
- This skill reports status; it does not opine on validity,
  enforceability, or freedom to operate. Any sentence that
  would read as such an opinion is rewritten as landscape
  description plus the boundary note.

## Step 8 — Integrate technical literature alongside patents

Papers, standards, technical reports, theses, and product
documentation are first-class prior art and trend evidence —
searched with their own logic, not as an afterthought:

- Tag every non-patent record `source_type` (`paper`,
  `standard`, `report`, `thesis`, `product_doc`, …) and keep
  it out of patent-family counting while including it in
  novelty and trend analysis where the purpose requires.
- Technical literature has no priority/family structure: dedup
  by DOI/title+author rules, date by publication date, and
  state the date logic difference explicitly when patent and
  non-patent records share a timeline.
- For novelty purposes, a dated non-patent disclosure can be
  the closest prior art; rank it by technical relevance, not
  by document type. For trend purposes, report patent and
  non-patent series separately before combining.
- Cross-links between a patent and a paper (same authors,
  cited in the patent, describing the same system) are
  recorded as observed links with their basis, same discipline
  as family links.

## Step 9 — Landscape analysis with evidence grading

From the grouped, deduplicated set, produce the analysis the
purpose requires (the script computes the mechanical parts):

- counts by jurisdiction and document type (publication vs
  grant vs utility model — kind-code aware, never pooled
  silently);
- timeline: families by earliest priority year; publications
  by year as a separate series; non-patent literature by
  publication year as a third;
- assignee landscape at family level (one invention counted
  once per assignee), with name-variant merging stated;
- classification and keyword frequency tables (with IPC/CPC
  rollup to subclass/class stated), used to show where the
  retrieved set concentrates and whether the Step 2 mapping
  matched reality;
- for novelty: closest-prior-art candidates ranked by
  technical overlap with the reference object, each with the
  specific features matched and not matched — feature-level
  reasons, not a bare similarity score;
- for FTO landscape: in-scope jurisdictions × apparently
  live rights, claim scope described only from claim text
  actually in the materials and source-located, plus the
  explicit non-legal-advice boundary;
- relevance screening is layered on the retrieved set with
  per-record reasons; records are never deleted from the
  search record to make the set look cleaner.

Grade every conclusion's evidence strength and attach the
grade where the conclusion is stated:

| Grade | Meaning |
|---|---|
| A — register-verified | Number/status/family confirmed on a green source with query date |
| B — corpus-supported | Stated in provided materials, internally consistent, no live register check |
| C — secondary | Yellow-source only, or OCR-derived field, or provisional (`title_inventor`) grouping |
| D — unknown | Field absent or sources conflict; conclusion withheld, manual-review action named |

Each C/D item carries a concrete manual-review suggestion
(which register, which number, what to confirm). A conclusion
without a grade, or a grade that outruns its source tier, is a
defect.

## Step 10 — The reproducible search report

Deliver `search_report.md` (the script generates the mechanical
sections; you complete the judgment sections) containing:
purpose and reference object; concept blocks with the
classification map and per-symbol justifications (including
`none justified` blocks); exact queries per axis per source;
the source inventory with tiers and the execution log;
normalization rules as applied; family grouping with口径,
basis per group, and the dedup report; legal-status table with
sources, as-of dates, conflicts, and unknowns; technical-
literature integration notes; landscape analysis with evidence
grades; authorization-boundary statement (what was not
accessed and what capability was lost); failure/gap statements;
and re-run instructions. Another searcher with the same source
access must be able to re-run the search from this report alone
and obtain a comparable set (allowing for register updates
since the logged dates).

`result.json` carries `case_id`, every output_contract field,
the grouped record set (or its artifact path per contract),
the execution log, the dedup/grouping audit trail, run status
(completed/partial with named limits), and uncertainties.

Failure degradation is explicit, never silent:

| Failure | Required handling |
|---|---|
| Source unavailable / login wall / licence missing | Log row with the refusal; tier stays red; affected conclusions downgraded; status = partial |
| Rate limit / export cap mid-retrieval | Retrieve what is possible, log the truncation point, mark counts as lower bounds |
| Zero hits on an axis | Reported as zero with the exact query — evidence about the strategy; broaden only as a logged strategy revision, never silently |
| Legal-status conflict across sources | Both values reported with sources and dates; grade D until a register check resolves it |
| Family basis missing (no family_id, no priority) | Provisional `title_inventor` grouping, flagged; counts reported with and without provisional groups |
| OCR boundary uncertain in a facsimile | Affected fields flagged `ocr-derived`; no attribution across the boundary; register confirmation named as the review action |
| Classification symbol unjustifiable for a block | Block searched by keywords only, `none justified` recorded; no invented symbol |
| Claim text absent from materials | Claim scope reported as `not examined — claim text not in materials`; no scope inferred from title/abstract |

## Configuration

All knobs live in two places: the search-strategy record
(purpose, concept blocks, classification map with
justifications, per-axis queries, source tiers, date logic)
written before execution, and the script's normalization /
grouping parameters (number parsing, title-folding, grouping
basis order, frequency rollup levels) in `patent_search.py`.
Changing the purpose or the classification map mid-run is a
strategy revision: log it with its reason and re-run the
affected queries. `sample/` is a worked example: 13 constructed
records (a four-jurisdiction family with an exact duplicate
carrying a conflicting legal status, a utility-model family, a
provisional title+inventor grouping, a same-title
different-inventor guard case, and three technical-literature
records) processed end-to-end (see `self-test.md`). Sample
records are synthetic and labelled as such; they demonstrate
mechanics, not real register data.

## Hard rules

- No fabricated patent numbers, dates, legal statuses, family
  memberships, classification symbols, or claim scopes.
  Unknown is stated, never papered over.
- Publication / application / grant numbers and priority /
  filing / publication / grant dates are never conflated;
  every number is quoted with its kind code.
- Family口径 (simple vs extended) and grouping basis are
  stated for every group; observed links are never upgraded
  to certified complete families; statuses and claim scopes
  are never transferred between family members.
- Legal status comes from a named source with an as-of date,
  or it is `unknown`. This skill describes landscapes; it does
  not conclude infringement, freedom-to-operate, or validity,
  and it is not legal advice.
- No paywall bypass, no scraping login-walled sources, no
  uploading restricted data; red-tier sources are listed as
  not executed with the capability loss stated.
- Same inputs → byte-identical outputs (deterministic script);
  strategy changes are versioned in the log; every conclusion
  carries its evidence grade.
