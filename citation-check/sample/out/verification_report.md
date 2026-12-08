# Citation & fact verification — findings

Claims: 15 (with verdict: 15); verdicts: {'supported': 4, 'partially_supported': 1, 'unsupported': 4, 'contradicted': 5, 'unverifiable_from_provided_sources': 1}; severity: {'S1': 3, 'S2': 6, 'S3': 7, 'S4': 11}; provisional verdicts awaiting review: 8.

## Claim ledger (summary view)

| ID | Anchor | Verdict | Severity | Correction |
|---|---|---|---|---|
| C001 | MS §Abstract ¶1 S1 | supported (provisional) | S4 | — |
| C002 | MS §Abstract ¶1 S2 | supported (provisional) | S4 | — |
| C003 | MS §Introduction ¶1 S1 | unsupported (provisional) | S3 | Supply a supporting source — none in the provided set supports this as written — or remove/soften the claim. |
| C004 | MS §Introduction ¶1 S2 | unsupported (provisional) | S2 | Remove the primacy/superlative assertion or supply a literature-search record that supports it. |
| C005 | MS §Results ¶1 S1 | contradicted | S2 | Replace the claimed value 60min with the source value 42min (SRC-02 ¶2 S1), or remove the claim. |
| C006 | MS §Results ¶1 S2 | partially_supported (provisional) | S3 | Restrict the claim to the source's population and conditions, or supply a source covering the claimed scope. |
| C007 | MS §Results ¶1 S3 | unsupported (provisional) | S3 | Supply a supporting source — none in the provided set supports this as written — or remove/soften the claim. |
| C008 | MS §Results ¶1 S4 | contradicted | S2 | Replace the claimed value 68% with the source value 16.5% (SRC-02 ¶2 S2), or remove the claim. |
| C009 | MS §Results ¶1 S5 | contradicted | S2 | Replace the claimed value 421 with the source value 2 (SRC-02 ¶2 S1), or remove the claim. |
| C010 | MS §Results ¶1 S6 | unverifiable_from_provided_sources | S4 | Provide the full text of the cited source so the deciding detail can be checked. |
| C011 | MS §Results ¶1 S7 | supported (provisional) | S4 | — |
| C012 | MS §Results ¶2 S1 | supported (provisional) | S4 | — |
| C013 | MS §Results ¶2 S2 | contradicted | S2 | Correct the quotation to the source's verbatim wording (SRC-02 ¶2 S1), or remove the quotation marks and paraphrase accu |
| C014 | MS §Results ¶2 S3 | unsupported | S1 | Add the missing bibliography entry and its source for [7], or remove the citation and any claim that rests on it. |
| C015 | MS §Conclusions ¶1 S1 | contradicted | S1 | Reverse or remove the claim: the cited source reports the opposite direction (SRC-02 ¶2 S1). |

## Findings

- **F01** [S1] dangling_marker: in-text numeric marker has no bibliography entry (anchors: [7]; claims: C014) Correction: Add the missing bibliography entry and source, or remove the citation.
- **F02** [S3] year_mismatch: surname matches bibliography entry Garcia 2020 but the year differs (anchors: (Garcia, 2018); claims: C003) Correction: Correct the marker year or the entry year to the source's actual year.
- **F03** [S3] uncited_entry: bibliography entry is never cited in the text (anchors: 4; claims: ) Correction: Cite the entry where it supports a claim or remove it from the bibliography.
- **F04** [S3] uncited_entry: bibliography entry is never cited in the text (anchors: 5; claims: ) Correction: Cite the entry where it supports a claim or remove it from the bibliography.
- **F05** [S4] mixed_citation_styles: both numeric and author-year markers appear; confirm the journal style allows this (anchors: ; claims: ) Correction: Unify citation style per journal requirements.
- **F06** [S3] probable_duplicate_reference: entry texts are 1.00 token-similar; confirm whether one work is listed twice (anchors: 2, 4; claims: ) Correction: Confirm whether one work is listed twice; merge if so.
- **F07** [S4] marker_covers_multiple_numeric_claims: one marker group carries 2 numbers; confirm each number is supported by that source (anchors: # Evening Screen Time and Adolescent Sleep (v2 self-test sample, fictional)  ## ; claims: ) Correction: Split the marker so each number is tied to its source.
- **F08** [S4] marker_covers_multiple_numeric_claims: one marker group carries 2 numbers; confirm each number is supported by that source (anchors: ## Results  Students with more than 2 h of evening screen time slept 60 min less; claims: ) Correction: Split the marker so each number is tied to its source.
- **F09** [S4] marker_covers_multiple_numeric_claims: one marker group carries 2 numbers; confirm each number is supported by that source (anchors: In our cohort (n = 421), screen time significantly reduced sleep duration (p = 0; claims: ) Correction: Split the marker so each number is tied to its source.
- **F10** [S4] marker_covers_multiple_numeric_claims: one marker group carries 2 numbers; confirm each number is supported by that source (anchors: Sleep duration declined among adolescents aged 12-18 between 2010 and 2020 [1].; claims: ) Correction: Split the marker so each number is tied to its source.
- **F11** [S4] marker_covers_multiple_numeric_claims: one marker group carries 3 numbers; confirm each number is supported by that source (anchors: The cohort report states that "68 of 412 students (16.5%) reported using phones ; claims: ) Correction: Split the marker so each number is tied to its source.
- **F12** [S2] possible_sample_size_inconsistency: several distinct n values appear; adjudicate whether they are subgroups or a contradiction (anchors: ; claims: ) Correction: Reconcile the sample sizes (subgroups vs contradiction) and correct the wrong one.

## Coverage checklist

- factual_verification: checked: every extracted claim received a mechanical verdict (number/quote recomputation, source search)
- citation_support: checked: markers resolved against the bibliography and each claim judged against its cited source text
- method_design: checked: causal wording screened against source design signals (2 excess flagged); full design re-review is out of scope for this audit
- statistical_reporting: checked: p/CI coherence recomputed per claim; sample-size consistency scanned across the manuscript
- argument_chain: checked: conclusion/abstract claims cross-checked against cited excerpts for direction and support (5 contradicted); selective-citation and circular-support patterns require reviewer confirmation
- academic_norms: checked: statement-presence scan for ethics/funding/conflict/data-availability (found: none of the four); source version/retraction signals taken only from provided material

## Gate failures

- none

## Gate warnings

- C009: p/CI incoherence — significance wording contradicts p=0.08
- quantity 'cohort_n' carries conflicting claim values: {'C002': 412.0, 'C009': 421.0}

Status: partial; unfilled contract fields: ['journal_submission_id'].
