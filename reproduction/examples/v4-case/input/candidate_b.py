"""Candidate B: threshold classifier evaluation.

Note: this candidate thresholds at 0.6, not the paper's stated 0.5 —
a planted implementation difference for the self-test.
"""
import csv
import json


def load(path="scores.csv"):
    rows = []
    with open(path, newline="") as f:
        for r in csv.DictReader(f):
            rows.append((int(r["label"]), float(r["score"])))
    return rows


def evaluate(rows, threshold=0.6):
    tp = sum(1 for y, s in rows if y == 1 and s >= threshold)
    fn = sum(1 for y, s in rows if y == 1 and s < threshold)
    fp = sum(1 for y, s in rows if y == 0 and s >= threshold)
    tn = sum(1 for y, s in rows if y == 0 and s < threshold)
    accuracy = (tp + tn) / len(rows)
    sensitivity = tp / (tp + fn)
    specificity = tn / (tn + fp)
    pos = [s for y, s in rows if y == 1]
    neg = [s for y, s in rows if y == 0]
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0
               for p in pos for n in neg)
    auc = wins / (len(pos) * len(neg))
    return {"accuracy": accuracy, "sensitivity": sensitivity,
            "specificity": specificity, "auc": auc,
            "tp": tp, "fn": fn, "fp": fp, "tn": tn}


if __name__ == "__main__":
    result = evaluate(load())
    print(json.dumps(result))
