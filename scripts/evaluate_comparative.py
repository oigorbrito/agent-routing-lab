#!/usr/bin/env python3
"""Independent comparative evaluator: run policies on identical task IDs and write reports.

    python scripts/evaluate_comparative.py --records R.jsonl --config C.json \
        --provenance P.json --out DIR [--artifact NAME=SHA256 ...]

Inputs must be synthetic fixtures or an explicitly authorised, separately gated
evaluation. This script refuses held-out split names. Exit codes: 0 success,
2 refused input. See docs/PHASE3-COMPARATIVE-EVALUATOR.md.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmark.comparative import EvaluationInputError, evaluate, write_reports  # noqa: E402


def _read_jsonl(path: Path) -> list[dict]:
    records = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError as exc:
            raise EvaluationInputError(f"{path}:{number} is not valid JSON: {exc}") from None
    return records


def _read_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise EvaluationInputError(f"{path} is not valid JSON: {exc}") from None
    if not isinstance(value, dict):
        raise EvaluationInputError(f"{path} must contain a JSON object")
    return value


def _artifacts(pairs: list[str]) -> dict[str, str]:
    out = {}
    for pair in pairs:
        if "=" not in pair:
            raise EvaluationInputError("--artifact must be NAME=SHA256")
        name, digest = pair.split("=", 1)
        out[name] = digest
    return out


def _summary(report: dict) -> str:
    lines = [f"{'policy':22} {'deployable':10} {'quality':>8} {'cost':>8} {'strong':>7} {'escal':>6} {'calls':>6} frontier"]
    for row in report["policies"]:
        lines.append(f"{row['name']:22} {str(row['deployable']):10} {row['mean_quality']:8.4f} {row['mean_cost']:8.4f} "
                     f"{row['strong_fraction']:7.2f} {row['escalation_rate']:6.2f} {row['calls_per_task']:6.2f} "
                     f"{'yes' if row['on_frontier'] else 'no'}")
    lines.append("\nsynthetic or authorised inputs only; oracle is an upper bound and not deployable; no ranking is published.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--provenance", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--artifact", action="append", default=[], metavar="NAME=SHA256")
    args = parser.parse_args(argv)
    try:
        report = evaluate(_read_jsonl(args.records), _read_json(args.config), _read_json(args.provenance),
                          artifact_hashes=_artifacts(args.artifact))
    except EvaluationInputError as exc:
        print(f"EVALUATION REFUSED: {exc}", file=sys.stderr)
        return 2
    digests = write_reports(report, args.out)
    print(_summary(report))
    print("\nfiles:")
    for name, digest in sorted(digests.items()):
        print(f"  {name}  sha256={digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
