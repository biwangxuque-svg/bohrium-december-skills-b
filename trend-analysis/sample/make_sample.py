#!/usr/bin/env python3
"""Deterministic synthetic bibliometric sample for trend_analysis.py.

Planted structure (2016-2025):
- "graph neural networks": steady growth (growing/mature)
- "quantum machine learning": near-absent until 2022, burst 2023-2025 (emerging)
- "expert systems": strong early, fades after 2020 (declining)
- "federated learning": rises 2018-2021, plateaus (mature/stable)
- term drift: "neural architecture search" (2017-2021) renamed "automl"
  (2022-2025) — same line of work, two labels; alias config merges them
- "case-based reasoning": present 2016-2019 only (abandoned candidate)
- "quantum machine learning" x "expert systems" never co-occur
  (unexplored-intersection candidate)

Synthetic data: it exercises the mechanics; it is not evidence about
any real field.
"""
import json
import random

rng = random.Random(20261208)
VENUES = ["JMLR", "NeurIPS", "ICML", "AAAI", "KBS", "Expert Syst. Appl.",
          "Nature Mach. Intell.", "arXiv"]
AUTHORS = [f"Author{i:02d}" for i in range(1, 41)]

# papers per year per topic (planted trajectories)
TRAJ = {
    "graph neural networks": [4, 6, 8, 10, 12, 14, 15, 16, 17, 18],
    "quantum machine learning": [0, 0, 1, 0, 1, 1, 2, 6, 9, 12],
    "expert systems": [12, 11, 10, 8, 6, 4, 3, 2, 2, 1],
    "federated learning": [0, 1, 3, 6, 9, 10, 10, 11, 10, 11],
    "neural architecture search": [0, 3, 5, 6, 5, 3, 0, 0, 0, 0],
    "automl": [0, 0, 0, 0, 0, 1, 4, 5, 6, 6],
    "case-based reasoning": [5, 4, 4, 3, 0, 0, 0, 0, 0, 0],
    "deep learning": [8, 9, 10, 11, 11, 12, 12, 12, 13, 13],
}
YEARS = list(range(2016, 2026))
SECONDARY = ["benchmark", "survey", "theory", "optimization", "robustness"]

records = []
n = 0
for topic, counts in TRAJ.items():
    for yi, year in enumerate(YEARS):
        for _ in range(counts[yi]):
            n += 1
            age = 2026 - year
            base = rng.randint(2, 40)
            citations = int(base * (age ** 1.3) * rng.uniform(0.4, 1.6))
            terms = [topic]
            if rng.random() < 0.35:
                terms.append(rng.choice(SECONDARY))
            if topic == "graph neural networks" and rng.random() < 0.3:
                terms.append("deep learning")
            if topic == "federated learning" and rng.random() < 0.25:
                terms.append("privacy")
            records.append({
                "id": f"P{n:03d}", "year": year, "terms": terms,
                "citations": citations,
                "venue": rng.choice(VENUES),
                "authors": rng.sample(AUTHORS, rng.randint(1, 4)),
                "title": f"Synthetic study {n} on {topic}",
            })

rng.shuffle(records)
with open("records.json", "w", encoding="utf-8") as f:
    json.dump({"records": records}, f, ensure_ascii=False, indent=1)
config = {"recent_years": 3, "min_term_support": 5, "min_recent_support": 3,
          "current_year": 2025,
          "aliases": {"automl": ["neural architecture search"]}}
with open("config.json", "w", encoding="utf-8") as f:
    json.dump(config, f, ensure_ascii=False, indent=1)
print(f"wrote {len(records)} records")
