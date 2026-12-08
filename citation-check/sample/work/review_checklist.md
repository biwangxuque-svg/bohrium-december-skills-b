# Review checklist — provisional verdicts to confirm

Each item below carries a mechanical verdict. Read the
claim against the excerpt; if you disagree, record an
override in overrides.json keyed by claim_id with the
fields you change (verdict, source_excerpt,
source_anchor, unsupported_part, missing_material,
searched_scope, severity, correction). Items you do
not override keep their mechanical verdict.

## C001 — supported (confidence high)
- Claim (MS §Abstract ¶1 S1): Adolescent sleep duration declined by 38 min over the past decade [1].
- Mechanical basis: 1 claim number(s) recompute as match against SRC-01 ¶2 S1; excerpt overlap 0.75
- Excerpt (SRC-01 ¶2 S1): Abstract: "Using repeated cross-sectional surveys from 2010 to 2020, we found that mean school-night sleep duration among adolescents aged 12-18 declined by 38 min over the decade.
- Confirm: semantic support of excerpt at SRC-01 ¶2 S1 for the full sentence (numbers already recomputed)

## C002 — supported (confidence high)
- Claim (MS §Abstract ¶1 S2): In our cohort (n = 412), evening screen time was associated with shorter sleep [2].
- Mechanical basis: 1 claim number(s) recompute as match against SRC-02 ¶2 S1; excerpt overlap 0.62
- Excerpt (SRC-02 ¶2 S1): Results: "In a school-based cohort (n = 412), students reporting more than 2 h of evening screen time slept on average 42 min less on school nights than peers reporting under 1 h (p = 0.003).
- Confirm: semantic support of excerpt at SRC-02 ¶2 S1 for the full sentence (numbers already recomputed)

## C003 — unsupported (confidence medium)
- Claim (MS §Introduction ¶1 S1): One large survey found that 68% of students use phones in bed (Garcia, 2018).
- Mechanical basis: searched provided source text; best excerpt overlap 0.11 at SRC-03 ¶1 S1 does not support the claim
- Excerpt (SRC-03 ¶1 S1): SRC-03 — Garcia & Smith 2020 (bibliography [3], full text provided)
- Confirm: a source passage supporting the claim, or confirmation that the mechanical search missed a paraphrased passage

## C004 — unsupported (confidence medium)
- Claim (MS §Introduction ¶1 S2): This is the first study to link evening screen time with adolescent sleep.
- Mechanical basis: superlative/primacy claim carries no citation and no provided source establishes it
- Excerpt (): 
- Confirm: a literature-search record or prior-art comparison covering the claimed scope

## C006 — partially_supported (confidence medium)
- Claim (MS §Results ¶1 S2): Evening light exposure delays melatonin onset by about 30 min in adolescents [3].
- Mechanical basis: core assertion located in cited source but exceeds it: population explicitly not studied by the cited source: ['adolescents']
- Excerpt (SRC-03 ¶2 S1): Results: "In 24 healthy adults aged 18-30, two hours of controlled evening light exposure delayed melatonin onset by 30 min compared with dim-light control.
- Confirm: semantic confirmation that the excess is real: compare claim scope/strength with SRC-03 ¶2 S1

## C007 — unsupported (confidence medium)
- Claim (MS §Results ¶1 S3): A meta-analysis reported a pooled correlation of r = 0.31 between screen time and poor sleep quality [1-3].
- Mechanical basis: searched provided source text; best excerpt overlap 0.18 at SRC-02 ¶2 S1 does not support the claim
- Excerpt (SRC-02 ¶2 S1): Results: "In a school-based cohort (n = 412), students reporting more than 2 h of evening screen time slept on average 42 min less on school nights than peers reporting under 1 h (p = 0.003).
- Confirm: a source passage supporting the claim, or confirmation that the mechanical search missed a paraphrased passage

## C011 — supported (confidence high)
- Claim (MS §Results ¶1 S7): Sleep duration declined among adolescents aged 12-18 between 2010 and 2020 [1].
- Mechanical basis: 2 claim number(s) recompute as match against SRC-01 ¶2 S1; excerpt overlap 1.00
- Excerpt (SRC-01 ¶2 S1): Abstract: "Using repeated cross-sectional surveys from 2010 to 2020, we found that mean school-night sleep duration among adolescents aged 12-18 declined by 38 min over the decade.
- Confirm: semantic support of excerpt at SRC-01 ¶2 S1 for the full sentence (numbers already recomputed)

## C012 — supported (confidence high)
- Claim (MS §Results ¶2 S1): The cohort report states that "68 of 412 students (16.5%) reported using phones in bed" [2].
- Mechanical basis: 3 claim number(s) recompute as match against SRC-02 ¶2 S2; excerpt overlap 0.80
- Excerpt (SRC-02 ¶2 S2): In the cohort, 68 of 412 students (16.5%) reported using phones in bed.
- Confirm: semantic support of excerpt at SRC-02 ¶2 S2 for the full sentence (numbers already recomputed)

