# Self-test — multi_db_search.py

Sample data is self-constructed (not a formal case): one PICO query
spec and 11 records in three native export schemas (PubMed, Scopus,
Europe PMC) with planted cross-source duplicates, a
preprint/published pair, a retracted record, a Scopus-only
conference paper, and fields systematically missing per source.

## Commands run

```bash
python3 multi_db_search.py translate sample/query_spec.json --out sample/translated_queries.json
python3 multi_db_search.py merge sample/records_pubmed.json sample/records_scopus.json \
    sample/records_europepmc.json --out sample/merged_result.json \
    --report sample/search_report.md --spec sample/query_spec.json \
    --translations sample/translated_queries.json
```

## Translation results (real output, abridged)

4 syntax families rendered from one spec. PubMed (excerpt):

```
("type 2 diabetes"[tiab] OR ... OR diabet*[tiab] OR "Diabetes Mellitus, Type 2"[Mesh])
AND ("continuous glucose monitoring"[tiab] OR CGM[tiab] OR ... OR "Blood Glucose Self-Monitoring"[Mesh])
AND (HbA1c[tiab] OR ... OR "Glycated Hemoglobin A"[Mesh])
AND ("glucose monitoring"[tiab:~3]) AND NOT (mice[tiab] OR murine[tiab])
AND (2015[dp] : 2026[dp]) AND english[la] AND "journal article"[pt] AND "review"[pt]
```

Losses/notes correctly emitted:

- PubMed: truncation on `diabet` disables automatic term mapping
  (note); proximity `[tiab:~3]` two-word limitation (note); NOT
  exclusion risk (note). No losses — MeSH present for every block.
- Scopus: `TITLE-ABS-KEY(...)`, `INDEXTERMS(...)` from Emtree,
  `glucose W/3 monitoring`, `PUBYEAR`/`LANGUAGE`/`DOCTYPE`
  limits; DOCTYPE code-system warning (note).
- Web of Science: `TS=(...)`, `NEAR/3`; 3 losses — controlled
  vocabulary (MeSH/Emtree) has no WoS equivalent, free text only.
- Europe PMC: `TITLE_ABS:"..."`; 4 losses — no controlled
  vocabulary, and proximity degraded to AND with the precision
  warning.

## Merge results (real output)

```
11 records -> 8 distinct papers (3 duplicates removed)
```

Dedup decisions (audit trail, verbatim):

- `pubmed#28973224 × scopus#2-s2.0-85030312345`: duplicate —
  identical DOI 10.1001/jama.2017.14503 (journal conflict
  `JAMA` vs full title resolved to the full name, variants listed)
- `pubmed#34928379 × europepmc#34928379`: duplicate — identical
  DOI 10.2337/dc21-1697 (PubMed DOI arrived as
  `https://doi.org/...`, normalized before matching)
- `pubmed#4 × scopus#2-s2.0-85190123456`: duplicate — identical
  normalized title + same first author + year within 1.
  This is the planted preprint/published pair (medRxiv 2023,
  DOI 10.1101/2023.05.01.23289456 → Diabetes Care 2024,
  DOI 10.2337/dc23-2010): merged record takes the published
  DOI/year/journal/type as primary, flags `version_pair_suspected`,
  and lists all four conflicts (journal, year, doi, type). The
  abstract missing from the PubMed preprint record is filled
  from the Scopus record, with provenance.

Coverage (real output):

- pubmed: 4 records → 4 clusters, 1 unique (C004)
- scopus: 4 records → 4 clusters, 2 unique (C007 retracted,
  C008 conference paper — the conference coverage Scopus was
  chosen for)
- europepmc: 3 records → 3 clusters, 2 unique (C001 meta-analysis,
  C003 editorial)
- overlaps: pubmed∩scopus 2, europepmc∩pubmed 1, europepmc∩scopus 0
- saturation (supplied order): +4 → 4, +2 → 6, +2 → 8
- systematic field gaps (<50% present): pmid weak in scopus;
  volume/pages weak in scopus and europepmc

Retraction handling: C007 carries `status: retracted` propagated
from the Scopus record, with the resolution note "record kept and
flagged, never silently dropped".

## Determinism and edge cases

- Re-running `merge` on the same inputs produces a byte-identical
  `merged_result.json` (`diff` clean).
- Empty input (`records: []`) → `0 records -> 0 distinct papers`,
  exit 0, valid JSON with zeroed coverage — no crash, no padding.
- Author parsing verified across shapes: structured
  `{last, fore}` lists (PubMed), `"Beck D., Bergenstal R.W."`
  (Scopus), `"Wright EE, Morgan LA"` (Europe PMC) all normalize
  to surname+initials; the preprint/published pair only merges
  after the `Surname Initial.` form parses correctly.

## Known limits of the sample

- Sample records are constructed to exercise the merge logic;
  they are not evidence about real database coverage. Real
  coverage claims require real exports.
- Title-Jaccard dedup is a guard-railed heuristic: pairs that
  pass the similarity threshold but fail the author/year guard
  are kept separate and flagged for arbitration rather than
  merged (by design).
