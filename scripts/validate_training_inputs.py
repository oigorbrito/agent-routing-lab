#!/usr/bin/env python3
"""Validate Phase 2 inputs. This command has no test-partition argument."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.phase2_inputs import TrainingInputError, validate_training_inputs


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-rows", type=Path, required=True)
    parser.add_argument("--validation-rows", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True,
                        help="train/validation-only manifest; never the full split manifest")
    args = parser.parse_args()
    try:
        result = validate_training_inputs(args.train_rows, args.validation_rows, args.manifest)
    except (TrainingInputError, OSError, ValueError, KeyError) as exc:
        print(f"PHASE 2 INPUT GATE FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
