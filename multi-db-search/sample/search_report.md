# Multi-database search report

**Research question:** In adults with type 2 diabetes, does continuous glucose monitoring improve glycemic control (HbA1c) compared with self-monitoring of blood glucose?

## Translated queries (execution-ready; run each in its own database)

### PubMed / MEDLINE (NCBI)

```
("type 2 diabetes"[tiab] OR "type 2 diabetes mellitus"[tiab] OR T2DM[tiab] OR diabet*[tiab] OR "Diabetes Mellitus, Type 2"[Mesh]) AND ("continuous glucose monitoring"[tiab] OR CGM[tiab] OR "flash glucose monitoring"[tiab] OR "glucose sensor"[tiab] OR "Blood Glucose Self-Monitoring"[Mesh]) AND (HbA1c[tiab] OR "glycated hemoglobin"[tiab] OR "glycaemic control"[tiab] OR "glycemic control"[tiab] OR "Glycated Hemoglobin A"[Mesh]) AND ("glucose monitoring"[tiab:~3]) AND NOT (mice[tiab] OR murine[tiab]) AND (2015[dp] : 2026[dp]) AND english[la] AND "journal article"[pt] AND "review"[pt]
```

- Note: Exclusion block 'animal_only' applied with NOT; NOT can remove relevant records that merely mention the excluded concept — prefer post-hoc screening when in doubt.
- Note: PubMed proximity [tiab:~N] only applies to two-word phrases; longer phrases must be split.
- Note: PubMed: truncation on 'diabet' disables automatic term mapping for that term and requires >=4 stem characters.

### Scopus (Elsevier)

```
TITLE-ABS-KEY("type 2 diabetes" OR "type 2 diabetes mellitus" OR T2DM OR diabet* OR INDEXTERMS("non insulin dependent diabetes mellitus")) AND TITLE-ABS-KEY("continuous glucose monitoring" OR CGM OR "flash glucose monitoring" OR "glucose sensor" OR INDEXTERMS("continuous glucose monitoring")) AND TITLE-ABS-KEY(HbA1c OR "glycated hemoglobin" OR "glycaemic control" OR "glycemic control" OR INDEXTERMS("hemoglobin A1c")) AND TITLE-ABS-KEY(glucose W/3 monitoring) AND NOT TITLE-ABS-KEY(mice OR murine) AND PUBYEAR > 2014 AND PUBYEAR < 2027 AND LANGUAGE("english") AND DOCTYPE(journal article) AND DOCTYPE(review)
```

- Note: Exclusion block 'animal_only' applied with NOT; NOT can remove relevant records that merely mention the excluded concept — prefer post-hoc screening when in doubt.
- Note: Scopus DOCTYPE codes (ar, re, cp, ...) differ from PubMed publication types; verify the mapping before running.

### Web of Science (Clarivate)

```
TS=("type 2 diabetes" OR "type 2 diabetes mellitus" OR T2DM OR diabet*) AND TS=("continuous glucose monitoring" OR CGM OR "flash glucose monitoring" OR "glucose sensor") AND TS=(HbA1c OR "glycated hemoglobin" OR "glycaemic control" OR "glycemic control") AND TS=(glucose NEAR/3 monitoring) AND NOT TS=(mice OR murine) AND PY=(2015-2026) AND LA=(english) AND DT=(journal article) AND DT=(review)
```

- LOSS: Web of Science (Clarivate): controlled vocabulary for block 'intervention' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- LOSS: Web of Science (Clarivate): controlled vocabulary for block 'outcome' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- LOSS: Web of Science (Clarivate): controlled vocabulary for block 'population' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- Note: Exclusion block 'animal_only' applied with NOT; NOT can remove relevant records that merely mention the excluded concept — prefer post-hoc screening when in doubt.

### Europe PMC / generic fielded Boolean

```
(TITLE_ABS:"type 2 diabetes" OR TITLE_ABS:"type 2 diabetes mellitus" OR TITLE_ABS:"T2DM" OR TITLE_ABS:"diabet*") AND (TITLE_ABS:"continuous glucose monitoring" OR TITLE_ABS:"CGM" OR TITLE_ABS:"flash glucose monitoring" OR TITLE_ABS:"glucose sensor") AND (TITLE_ABS:"HbA1c" OR TITLE_ABS:"glycated hemoglobin" OR TITLE_ABS:"glycaemic control" OR TITLE_ABS:"glycemic control") AND (TITLE_ABS:"glucose" AND TITLE_ABS:"monitoring") AND NOT (TITLE_ABS:"mice" OR TITLE_ABS:"murine") AND (FIRST_PDATE:[2015-01-01 TO 2026-12-31]) AND LANG:"english" AND PUB_TYPE:"journal article" AND PUB_TYPE:"review"
```

- LOSS: Europe PMC / generic fielded Boolean: controlled vocabulary for block 'intervention' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- LOSS: Europe PMC / generic fielded Boolean: controlled vocabulary for block 'outcome' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- LOSS: Europe PMC / generic fielded Boolean: controlled vocabulary for block 'population' (emtree, mesh) has no equivalent field here; free-text synonyms only — expect recall change vs. the vocabulary-backed databases.
- LOSS: Europe PMC / generic fielded Boolean: proximity (glucose NEAR/3 monitoring) unsupported; degraded to AND — precision will drop, screen manually.
- Note: Exclusion block 'animal_only' applied with NOT; NOT can remove relevant records that merely mention the excluded concept — prefer post-hoc screening when in doubt.

## Merge outcome

- Input records: 11
- Distinct papers after dedup: 8
- Duplicates removed: 3

## Merged records

### C001 — Efficacy of Continuous Glucose Monitoring in Type 2 Diabetes: A Systematic Review and Meta-Analysis
- Sources: europepmc | members: europepmc#34265501
- Year: 2021 | Journal: Diabetes Research and Clinical Practice | DOI: 10.1016/j.diabres.2021.108951 | Type: review | Status: None
- Missing in all sources: volume, pages

### C002 — Use of Continuous Glucose Monitoring in Type 2 Diabetes: A Real-World Analysis
- Sources: europepmc, pubmed | members: pubmed#34928379, europepmc#34928379
- Year: 2022 | Journal: Diabetes Care | DOI: 10.2337/dc21-1697 | Type: article | Status: None

### C003 — Continuous Glucose Monitoring in Type 2 Diabetes: Where Next?
- Sources: europepmc | members: europepmc#36095123
- Year: 2022 | Journal: Diabetes Care | DOI: 10.2337/dci22-0042 | Type: editorial | Status: None
- Missing in all sources: volume, pages

### C004 — Novel glucose-sensing technology and hypoglycaemia in type 1 diabetes: a multicentre, non-masked, randomised controlled trial
- Sources: pubmed | members: pubmed#27634580
- Year: 2016 | Journal: Lancet | DOI: 10.1016/s0140-6736(16)31535-5 | Type: article | Status: None

### C005 — Effect of Continuous Glucose Monitoring on Glycemic Control in Adults With Type 2 Diabetes Treated With Basal Insulin: A Randomized Clinical Trial
- Sources: pubmed, scopus | members: pubmed#28973224, scopus#2-s2.0-85030312345
- Year: 2017 | Journal: JAMA - Journal of the American Medical Association | DOI: 10.1001/jama.2017.14503 | Type: article | Status: None
- Conflict [journal]: ['JAMA', 'JAMA - Journal of the American Medical Association'] — journal of record (longest full name) kept; preprint-server/abbreviation variants listed

### C006 — Continuous Glucose Monitoring and HbA1c Reduction in Type 2 Diabetes: A Pragmatic Trial
- Sources: pubmed, scopus | members: pubmed#4, scopus#2-s2.0-85190123456
- Year: 2024 | Journal: Diabetes Care | DOI: 10.2337/dc23-2010 | Type: article | Status: None
- Version pair suspected (multiple DOIs): cite the published version.
- Conflict [journal]: ['Diabetes Care', 'medRxiv'] — journal of record (longest full name) kept; preprint-server/abbreviation variants listed
- Conflict [year]: [2023, 2024] — published version's year kept as primary; preprint year listed
- Conflict [doi]: ['10.1101/2023.05.01.23289456', '10.2337/dc23-2010'] — multiple distinct identifiers — typical of preprint/published pair; published version's identifier is primary, all kept in cluster record
- Conflict [type]: ['article', 'preprint'] — types differ across sources (e.g. preprint vs article); published type is primary, all retained in cluster detail
- Missing in all sources: pmid, volume, pages

### C007 — Continuous Glucose Monitoring Halves HbA1c in One Week: A Single-Centre Report
- Sources: scopus | members: scopus#2-s2.0-85055500011
- Year: 2020 | Journal: Journal of Rapid Results | DOI: 10.9999/fake.2020.001 | Type: article | Status: retracted
- Conflict [status]: ['retracted'] — retraction flag propagated to merged record; record kept and flagged, never silently dropped
- Missing in all sources: pmid, volume, pages

### C008 — Sensor Wear-Time and Glycemic Outcomes in Type 2 Diabetes: Interim Cohort Results
- Sources: scopus | members: scopus#2-s2.0-85170098765
- Year: 2023 | Journal: Diabetes | DOI: 10.2337/db23-1234-p | Type: conference | Status: None
- Missing in all sources: pmid, volume, pages

## Coverage

- **pubmed**: 4 records, contributed to 4 clusters, 1 unique (C004)
- **scopus**: 4 records, contributed to 4 clusters, 2 unique (C007, C008)
- **europepmc**: 3 records, contributed to 3 clusters, 2 unique (C001, C003)

- Overlap pubmed ∩ scopus: 2 clusters
- Overlap europepmc ∩ pubmed: 1 clusters
- Overlap europepmc ∩ scopus: 0 clusters

- After pubmed: +4 new, cumulative 4
- After scopus: +2 new, cumulative 6
- After europepmc: +2 new, cumulative 8

_Cumulative counts depend on source order; a source added last looks weaker than it is. Judge unique contribution from unique_clusters, not from position._

Fields present in <50% of a source's records (systematic gaps):
- pmid: weak in scopus
- volume: weak in scopus, europepmc
- pages: weak in scopus, europepmc

## Dedup decisions (audit trail)

- pubmed#28973224 × scopus#2-s2.0-85030312345: duplicate — identical DOI 10.1001/jama.2017.14503
- pubmed#34928379 × europepmc#34928379: duplicate — identical DOI 10.2337/dc21-1697
- pubmed#4 × scopus#2-s2.0-85190123456: duplicate — identical normalized title + same first author + year within 1

## Reproducibility

Re-run: `python3 multi_db_search.py merge <record files...> --out merged_result.json --report search_report.md`. Same inputs produce byte-identical outputs. Hit counts above are counts of the supplied exports, not live database counts.
