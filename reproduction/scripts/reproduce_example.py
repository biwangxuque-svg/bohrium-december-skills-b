#!/usr/bin/env python3
"""Worked-example reproduction runner for the synthetic threshold-classifier
paper in examples/. Re-derives the paper's reported statistics from the
released per-sample scores under each candidate reading the paper supports:

  ge_threshold    Section 3 reading, predict positive when score >= 0.5
  gt_threshold    Section 3 reading, predict positive when score > 0.5
                  (the paper's prose says "above the threshold" and never
                  states the tie rule; one positive sample sits at 0.500)
  normalized_z0   Appendix A reading, z-score normalize, threshold 0

AUC is computed three ways: rank-based (Mann-Whitney with tie 0.5),
full-ROC trapezoidal (independent recomputation path), and coarse-grid
trapezoidal at decile thresholds (a candidate metric variant).

Emits obtained.json (for compare_results.py) and checks.json (confusion
counts, tie samples, AUC cross-checks — the evidence used to refute or
support implementation_difference during attribution).

Usage:
  reproduce_example.py [raw_data.csv] [--out-dir DIR]
Exit codes: 0 = ran; 2 = input error.
"""

import argparse
import csv
import json
import os
import sys


def load(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    data = []
    for r in rows:
        data.append((r["sample_id"], int(r["label"]), float(r["score"])))
    return data


def confusion(data, rule):
    tp = sum(1 for _, y, s in data if y == 1 and rule(s))
    fp = sum(1 for _, y, s in data if y == 0 and rule(s))
    n_pos = sum(1 for _, y, _ in data if y == 1)
    n_neg = sum(1 for _, y, _ in data if y == 0)
    return tp, n_pos - tp, fp, n_neg - fp


def metrics(data, rule):
    tp, fn, fp, tn = confusion(data, rule)
    n = tp + fn + fp + tn
    return {
        "confusion": {"tp": tp, "fn": fn, "fp": fp, "tn": tn},
        "accuracy": (tp + tn) / n,
        "sensitivity": tp / (tp + fn),
        "specificity": tn / (tn + fp),
    }


def rank_auc(data):
    pos = [s for _, y, s in data if y == 1]
    neg = [s for _, y, s in data if y == 0]
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0
               for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def trapezoid_auc(data, thresholds):
    pos = [s for _, y, s in data if y == 1]
    neg = [s for _, y, s in data if y == 0]
    pts = [(0.0, 0.0)]
    for t in thresholds:
        pts.append((sum(1 for s in neg if s >= t) / len(neg),
                    sum(1 for s in pos if s >= t) / len(pos)))
    pts.append((1.0, 1.0))
    return sum((pts[i + 1][0] - pts[i][0]) * (pts[i + 1][1] + pts[i][1]) / 2
               for i in range(len(pts) - 1))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("csv", nargs="?", default="raw_data.csv")
    ap.add_argument("--out-dir", default=".")
    args = ap.parse_args()

    try:
        data = load(args.csv)
    except (OSError, KeyError, ValueError) as e:
        print(f"input error: {e}", file=sys.stderr)
        return 2

    scores = [s for _, _, s in data]
    mu = sum(scores) / len(scores)
    sd = (sum((x - mu) ** 2 for x in scores) / len(scores)) ** 0.5

    variants = {
        "ge_threshold": metrics(data, lambda s: s >= 0.5),
        "gt_threshold": metrics(data, lambda s: s > 0.5),
        "normalized_z0": metrics(data, lambda s: (s - mu) / sd >= 0),
    }

    auc_rank = rank_auc(data)
    auc_full = trapezoid_auc(data, sorted(set(scores), reverse=True))
    auc_coarse = trapezoid_auc(data, [0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3, 0.2, 0.1])
    mean_pos = sum(s for _, y, s in data if y == 1) / sum(
        1 for _, y, _ in data if y == 1)
    tie_samples = [sid for sid, _, s in data if s == 0.5]

    results = []
    for target, key in [("T1", "accuracy"), ("T2", "sensitivity"),
                        ("T3", "specificity")]:
        for vname, vm in variants.items():
            results.append({
                "id": target, "variant": vname, "value": vm[key],
                "run_ref": "reproduce_example.py",
                "params_ref": "targets.json tolerance_policy; decision log D-001..D-003",
            })
    results.append({"id": "T4", "variant": "rank_auc", "value": auc_rank,
                    "run_ref": "reproduce_example.py"})
    results.append({"id": "T4", "variant": "independent_recompute_full_roc",
                    "value": auc_full, "run_ref": "reproduce_example.py",
                    "params_ref": "discriminating check for implementation_difference"})
    results.append({"id": "T4", "variant": "coarse_grid_auc", "value": auc_coarse,
                    "run_ref": "reproduce_example.py",
                    "params_ref": "discriminating check for metric variant"})
    results.append({"id": "T5", "variant": "primary", "value": mean_pos,
                    "run_ref": "reproduce_example.py"})

    checks = {
        "n_samples": len(data),
        "tie_samples_at_0.500": tie_samples,
        "normalization": {"mean": mu, "sd_population": sd},
        "variants": variants,
        "auc": {
            "rank_mann_whitney": auc_rank,
            "full_roc_trapezoid": auc_full,
            "coarse_grid_trapezoid": auc_coarse,
            "rank_vs_full_roc_abs_diff": abs(auc_rank - auc_full),
        },
        "mean_positive_score": mean_pos,
    }

    os.makedirs(args.out_dir, exist_ok=True)
    with open(os.path.join(args.out_dir, "obtained.json"), "w", encoding="utf-8") as f:
        json.dump({"results": results}, f, indent=2)
        f.write("\n")
    with open(os.path.join(args.out_dir, "checks.json"), "w", encoding="utf-8") as f:
        json.dump(checks, f, indent=2)
        f.write("\n")

    for name, vm in variants.items():
        c = vm["confusion"]
        print(f"{name}: TP={c['tp']} FN={c['fn']} FP={c['fp']} TN={c['tn']} "
              f"acc={vm['accuracy']:.4f} sens={vm['sensitivity']:.4f} "
              f"spec={vm['specificity']:.4f}")
    print(f"AUC rank={auc_rank:.4f} full_roc={auc_full:.4f} "
          f"coarse={auc_coarse:.4f}")
    print(f"mean positive score={mean_pos:.4f}; tie samples: {tie_samples}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
