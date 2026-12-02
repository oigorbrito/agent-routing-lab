#!/usr/bin/env python3
"""RETIRED combined runner: use the isolated Phase 2/Phase 3 entry points.

Opt-in and excluded from CI. Requires the pinned upstream checkouts, their
dependencies, and the exact RouterBench 0-shot pickle in --data-dir.

Decision inputs are predicted scores from train-only scorers. Validation
outcomes calibrate thresholds; test outcomes are reserved for reporting.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FRUGAL_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
LRE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"
ROUTERBENCH_SHA256 = "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_tree(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): sha256(path)
        for path in sorted(directory.rglob("*")) if path.is_file()
    }


def verify_commit(repository: Path, expected: str) -> None:
    actual = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != expected:
        raise RuntimeError(
            f"Upstream checkout mismatch at {repository}: expected {expected}, got {actual}"
        )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, required=True,
                   help="directory containing routerbench_0shot.pkl")
    p.add_argument("--frugalgpt-src", type=Path, required=True,
                   help="FrugalGPT checkout source directory")
    p.add_argument("--lre-root", type=Path, required=True,
                   help="LLM Routing Engine checkout root")
    p.add_argument("--run-dir", type=Path, default=ROOT / "runs" / "routerbench-personal")
    p.add_argument("--weak", default="mistral-7b")
    p.add_argument("--strong", default="gpt-4")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--test-frac", type=float, default=0.2)
    p.add_argument("--val-frac", type=float, default=0.1)
    p.add_argument("--quality-retention", type=float, default=0.95)
    p.add_argument("--budgets", type=int, default=21)
    p.add_argument("--router-epochs", type=int, default=60)
    p.add_argument("--verifier-epochs", type=int, default=40)
    return p.parse_args()


def main() -> int:
    print(
        "REFUSED: this legacy runner combines training, validation calibration, "
        "and held-out evaluation. Use experiments/routerbench_train_only.py "
        "with isolated train/validation partitions. A separate Phase 3 evaluator "
        "must be used only after explicit authorization.",
        file=sys.stderr,
    )
    return 2

if __name__ == "__main__":
    raise SystemExit(main())
