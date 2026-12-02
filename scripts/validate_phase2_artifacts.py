#!/usr/bin/env python3
"""Validate a completed RouterBench Phase 2 artifact package without inference."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.phase2_artifacts import ArtifactValidationError, validate_phase2_artifacts


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = validate_phase2_artifacts(args.artifacts_dir)
    except (ArtifactValidationError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"PHASE 2 ARTIFACT GATE FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
