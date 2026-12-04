#!/usr/bin/env python3
"""Read-only audit of a Phase 2 artifact package and of the train-only isolation.

    python scripts/audit_phase2_package.py --artifacts-dir DIR [--pins docs/phase2-pins.json] [--report out.json]

Exit code 0 only when the verdict is PASS. ``INCOMPLETE`` (some checks need external
evidence) and ``FAIL`` exit non-zero. The audit never reads a test partition.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.phase2_audit import run_audit  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--pins", type=Path, default=ROOT / "docs" / "phase2-pins.json")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args(argv)
    report = run_audit(args.artifacts_dir, args.pins, ROOT)
    data = report.as_dict()
    text = json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"
    if args.report:
        with open(args.report, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
    for check in data["checks"]:
        print(f"{check['status']:15} {check['check_id']:32} {check['detail']}")
    print(f"\nverdict: {data['verdict']}  counts: {data['counts']}")
    return 0 if data["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
