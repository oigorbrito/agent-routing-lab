#!/usr/bin/env python3
"""Build or verify the train-only Phase 2 handoff bundle. Does not train or run inference.

Examples:
  python scripts/build_phase2_handoff.py build --source-dir <provisioned output> --output-dir <new dir>
  python scripts/build_phase2_handoff.py verify --handoff-dir <handoff dir>
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.phase2_handoff import HandoffError, build_handoff, verify_handoff
from benchmark.phase2_inputs import TrainingInputError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="copy and validate train/validation inputs only")
    build.add_argument("--source-dir", type=Path, required=True)
    build.add_argument("--output-dir", type=Path, required=True)
    build.add_argument("--embed-manifest", type=Path, default=None)
    build.add_argument("--embed-snapshot", type=Path, default=None)

    verify = sub.add_parser("verify", help="re-check an existing handoff bundle")
    verify.add_argument("--handoff-dir", type=Path, required=True)

    args = parser.parse_args()
    try:
        if args.command == "build":
            result = build_handoff(
                args.source_dir, args.output_dir,
                embed_manifest=args.embed_manifest, embed_snapshot=args.embed_snapshot,
            )
            print(json.dumps({"status": "built", "rows": result["rows"], "files": result["files"]}, indent=2))
        else:
            print(json.dumps(verify_handoff(args.handoff_dir), indent=2))
    except (HandoffError, TrainingInputError, OSError, ValueError, KeyError) as exc:
        print(f"PHASE 2 HANDOFF FAILED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
