# Coverage report template — 检索覆盖率与遗漏分析

Copy this structure for the human-readable report (`coverage_report.md`).
Every number must trace to the per-item status table or a logged
supplementary round. Delete sections that do not apply; never leave a
number without its numerator/denominator.

## 1. Question and audited search
- Research question (one sentence) and concept blocks.
- Per source: verbatim query, fields searched, date/language/type
  limits, run date, records returned (as provided; "not provided"
  where absent).

## 2. Reference set (denominator)
- Provenance, version, freeze date.
- Raw items → duplicates merged (list) → eligible denominator;
  retracted/withdrawn excluded (list); unavailable-full-text items
  retained in denominator (list).
- Limitation: what relevant literature this set itself may miss.

## 3. Coverage
- Combined recall: hits/eligible = value; omission rate.
- Adjudication interval: recall if all pending candidates confirmed.
- Per source: records, seed hits, seed recall, unique seed
  contributions, unique records, leave-one-out loss.

## 4. Overlap and saturation
- Pairwise intersections/unions/Jaccard (records and seeds).
- Cumulative recall by source order; where marginal seed yield
  reaches zero.

## 5. Missed items (one row each — no silent drops)
| Seed | Primary cause | Contributing causes | Evidence | Evidence still needed |
|---|---|---|---|---|

## 6. Query diagnostics
- Per-query seed recall; block ablations run (or term-evidence
  attribution, labeled as such); blocks proven over-narrow.

## 7. Citation chasing
- Backward/forward: candidates examined, new relevant items,
  missed seeds recovered.

## 8. Unknown-item bound (capture-recapture)
- Per pair: n1, n2, m, Chapman estimate, 95% CI, estimated unseen.
- Assumptions and downward-bias warning, verbatim.

## 9. Supplementary rounds and measured gain
| Round | Change (verbatim) | Records | New reference hits | Recall before → after |
|---|---|---|---|---|

## 10. Residual omission and stopping statement
- Residual misses by cause; which are out-of-scope by protocol.
- Stopping rule met? (full round with zero new reference hits +
  all residuals explained) — yes/no with evidence.

## 11. Verification
- Recomputation check, adjudication audit result, cause exemplars
  verified, baseline → final recall.

## 12. Limitations and reproducibility
- Reference-set completeness limits; approximate-match risk;
  capture-recapture assumption violations.
- Input hash, script version, matching thresholds.
