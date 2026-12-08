#!/usr/bin/env python3
"""Generate the synthetic worked-example dataset (deterministic, seed 7).

60 samples: 30 positive, 30 negative. Scores ~ N(0.65, 0.18) for positives,
N(0.35, 0.18) for negatives, clipped to [0.02, 0.98], rounded to 3 decimals.
One positive score is set to exactly 0.500 to exercise the threshold
tie-rule ambiguity used in the worked example.
"""
import csv
import random

rng = random.Random(7)
rows = []
for i in range(30):
    s = min(0.98, max(0.02, rng.gauss(0.65, 0.18)))
    rows.append((f"P{i+1:02d}", 1, round(s, 3)))
for i in range(30):
    s = min(0.98, max(0.02, rng.gauss(0.35, 0.18)))
    rows.append((f"N{i+1:02d}", 0, round(s, 3)))
# Plant the tie: first positive sits exactly on the 0.5 threshold.
rows[0] = (rows[0][0], 1, 0.500)

with open("raw_data.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["sample_id", "label", "score"])
    w.writerows(rows)
print(f"wrote raw_data.csv: {len(rows)} rows")
