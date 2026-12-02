#!/usr/bin/env python3
"""Validate a normalized RouterBench corpus before any policy evaluation."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.corpus import CorpusValidationError, validate_corpus


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--rows", type=Path, required=True, help="normalized JSONL corpus")
    args = parser.parse_args()
    try:
        result = validate_corpus(args.manifest, args.rows)
    except (CorpusValidationError, OSError) as exc:
        print(f"CORPUS INVALID: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"status": "valid", **result}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
