#!/usr/bin/env python3
"""Verify and normalize the pinned RouterBench 0-shot corpus in an isolated runner."""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmark.routerbench import RouterBenchPreflightError, provision

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="downloaded official pickle")
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = provision(args.input, args.output_dir)
    except (RouterBenchPreflightError, OSError) as exc:
        print(f"ROUTERBENCH PREFLIGHT FAILED: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
