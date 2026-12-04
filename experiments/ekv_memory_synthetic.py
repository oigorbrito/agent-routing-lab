"""Offline, synthetic equal-budget comparison of memory retrieval strategies.

Runs both strategies on the same governed store built from seeded synthetic sessions.
Prints the deterministic report as JSON. Latency is printed only with --latency,
because it depends on the machine and must not be compared across machines.

No embedding provider, no network, no private data and no held-out benchmark data is used.
"""
from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from memory.evaluation import run_comparison  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--latency", action="store_true", help="also print machine-dependent latency")
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory() as tmp:
        report, latency = run_comparison(args.seed, Path(tmp) / "memory.sqlite")
    print(json.dumps(report, indent=2, sort_keys=True))
    if args.latency:
        print(json.dumps(latency, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
