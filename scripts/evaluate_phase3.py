#!/usr/bin/env python3
"""Evaluate completed held-out cascade runs; this command never invokes models."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.phase3_evaluator import EvaluationInputError, evaluate_held_out
from benchmark.run_records import RunRecordError


def load_run_records(path: str | Path) -> list[dict[str, Any]]:
    """Load one completed evaluator record per non-empty JSONL line."""
    source = Path(path)
    if source.is_symlink() or not source.is_file():
        raise RunRecordError("run-record input must be a regular, non-symlink file")
    try:
        lines = source.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise RunRecordError(f"cannot read run-record input: {exc}") from exc

    records: list[dict[str, Any]] = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
        except json.JSONDecodeError as exc:
            raise RunRecordError(f"run-record JSONL line {number} is invalid: {exc}") from exc
        if not isinstance(value, dict):
            raise RunRecordError(f"run-record JSONL line {number} must be an object")
        records.append(value)
    if not records:
        raise RunRecordError("run-record JSONL file contains no records")
    return records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifacts-dir", type=Path, required=True,
                        help="validated Phase 2 artifact package")
    parser.add_argument("--test-manifest", type=Path, required=True,
                        help="test-only manifest; its partition is read by the evaluator")
    parser.add_argument("--run-records", type=Path, required=True,
                        help="JSONL file with one completed run record per held-out query ID")
    parser.add_argument(
        "--confirm-held-out-evaluation",
        action="store_true",
        required=True,
        help="explicitly confirm evaluation of the held-out test partition",
    )
    args = parser.parse_args(argv)

    try:
        records = load_run_records(args.run_records)
        result = evaluate_held_out(args.artifacts_dir, args.test_manifest, records)
    except (EvaluationInputError, RunRecordError, OSError, ValueError, KeyError, TypeError) as exc:
        print(f"PHASE 3 EVALUATION FAILED: {exc}", file=sys.stderr)
        return 2

    print(json.dumps(result, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
