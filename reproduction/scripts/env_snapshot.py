#!/usr/bin/env python3
"""Record a reproducible environment snapshot for a reproduction run.

Stdlib only. Emits env_snapshot.json with: interpreter version and
executable, platform, CPU count, installed distribution versions
(importlib.metadata), an allowlist of environment variables, and
SHA-256 + size for each input file passed on the command line.

The snapshot is evidence for Step 6 attribution (environment_difference)
and for third-party re-runs: it records the environment that actually
produced the numbers, not the one the paper declared. Compare the two;
every mismatch is a register entry.

Usage:
  env_snapshot.py [--out env_snapshot.json] [input_file ...]
Exit codes: 0 = snapshot written; 2 = an input file could not be hashed.
"""

import argparse
import hashlib
import importlib.metadata
import json
import os
import platform
import sys

ENV_ALLOWLIST = ["PATH", "PYTHONHASHSEED", "OMP_NUM_THREADS",
                 "CUDA_VISIBLE_DEVICES", "TZ"]


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", default="env_snapshot.json")
    ap.add_argument("inputs", nargs="*")
    args = ap.parse_args()

    packages = {}
    for dist in importlib.metadata.distributions():
        name = dist.metadata.get("Name")
        if name:
            packages[name] = dist.version

    files = []
    status = 0
    for path in args.inputs:
        try:
            files.append({
                "path": path,
                "sha256": sha256_of(path),
                "size_bytes": os.path.getsize(path),
            })
        except OSError as e:
            files.append({"path": path, "error": str(e)})
            status = 2

    snapshot = {
        "python": {
            "version": platform.python_version(),
            "executable": sys.executable,
            "implementation": platform.python_implementation(),
        },
        "platform": {
            "system": platform.system(),
            "release": platform.release(),
            "machine": platform.machine(),
        },
        "cpu_count": os.cpu_count(),
        "environment_allowlist": {
            k: os.environ.get(k) for k in ENV_ALLOWLIST
        },
        "packages": dict(sorted(packages.items())),
        "input_files": files,
    }

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(snapshot, f, indent=2, ensure_ascii=False)
        f.write("\n")
    print(f"snapshot written: {args.out} "
          f"({len(packages)} packages, {len(files)} input files)")
    return status


if __name__ == "__main__":
    sys.exit(main())
