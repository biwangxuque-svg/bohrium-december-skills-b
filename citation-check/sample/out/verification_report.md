# Citation & fact verification — findings

Claims: 12 (with verdict: 12); verdicts: {'supported': 3, 'partially_supported': 2, 'unsupported': 2, 'contradicted': 3, 'unverifiable_from_provided_sources': 2}; severity: {'S1': 1, 'S2': 9, 'S3': 4, 'S4': 3}.

## Claim ledger (summary view)

| ID | Anchor | Verdict | Severity | Correction |
|---|---|---|---|---|
| C001 | MS §Abstract ¶1 S1 | supported | S4 | — |
| C002 | MS §Abstract ¶1 S2 | supported | S4 | — |
| C003 | MS §Introduction ¶1 S1 | unverifiable_from_provided_sources | S2 | Supply the Garcia 2018 source and bibliography entry, or delete the 68% statistic. |
| C004 | MS §Introduction ¶1 S2 | unsupported | S3 | Remove 'first', or document a systematic search supporting priority; the provided references already contradict priority |
| C005 | MS §Results ¶1 S1 | contradicted | S2 | Replace 60 min with the source value 42 min (SRC-02 Results). |
| C006 | MS §Results ¶1 S2 | partially_supported | S2 | Restrict to adults ('in adults; adolescent effects untested in SRC-03') or supply adolescent evidence. |
| C007 | MS §Results ¶1 S3 | unsupported | S2 | Remove the meta-analysis claim and r = 0.31, or supply the actual meta-analysis; do not re-point [1-3] at it. |
| C008 | MS §Results ¶1 S4 | contradicted | S2 | Replace 68% with 16.5% (68 of 412, SRC-02 Results). |
| C009 | MS §Results ¶1 S5 | partially_supported | S2 | Rewrite associationally with the source statistics: 'screen time was associated with shorter sleep (n = 412; 42 min cont |
| C010 | MS §Results ¶1 S6 | unverifiable_from_provided_sources | S3 | Supply the SRC-06 full text subgroup results, or delete the subgroup claim. |
| C011 | MS §Results ¶1 S7 | supported | S4 | — |
| C012 | MS §Conclusions ¶1 S1 | contradicted | S1 | Rewrite to the supported associational claim ('evening screen time was associated with shorter sleep, SRC-02') or remove |

## Findings

- **F01** [S3] academic_norm: Patel & Nguyen 2022 is listed twice under keys [2] and [4] (audit: probable_duplicate_reference; [4] is also uncited); one work must carry one key. (anchors: MS References [2]; MS References [4]; claims: ) Correction: Delete entry [4] and renumber, or merge into [2].
- **F02** [S3] citation_support: Kim 2019 [5] is never cited (audit: uncited_entry) and no source material was provided for it. (anchors: MS References [5]; claims: ) Correction: Cite it where it supports a claim or remove the entry.
- **F03** [S2] citation_support: In-text marker (Garcia, 2018) resolves to no bibliography entry: the audit flags year_mismatch (surname matches Garcia 2020 [3]; no 2018 Garcia work is listed or provided). (anchors: MS §Introduction ¶1 S1; claims: C003) Correction: Supply the entry and source, or delete the sentence (see C003).
- **F04** [S2] numeric_statistical: Cohort size is n = 412 in the abstract and source but n = 421 in Results; one quantity, two values. (anchors: MS §Abstract ¶1 S2; MS §Results ¶1 S5; SRC-02 Results; claims: C002, C009) Correction: Use n = 412 throughout (SRC-02 Results).
- **F05** [S2] numeric_statistical: 'significantly reduced' is asserted at p = 0.08; significance language contradicts the reported statistic. (anchors: MS §Results ¶1 S5; claims: C009) Correction: Report the source contrast (p = 0.003) associationally or drop 'significantly' (see C009).

## Coverage checklist

- factual_verification: checked
- citation_support: checked
- method_design: checked
- statistical_reporting: checked
- argument_chain: checked
- academic_norms: checked

## Gate failures

- none

## Gate warnings

- C009: p/CI incoherence — significance wording contradicts p=0.08
- quantity 'cohort_n' carries conflicting claim values: {'C002': 412.0, 'C009': 421.0}

Status: completed; unfilled contract fields: none.
