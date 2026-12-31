#!/usr/bin/env python3
"""Run a configured harness from an importable Python factory.

The factory must return (HarnessRuntime, request). Provider clients, native
artifacts, embeddings and the explicit execution_path are constructed by that
factory; this CLI never discovers credentials or downloads artifacts.
"""
from __future__ import annotations

import argparse
from dataclasses import asdict
import importlib
import json
import sys
from pathlib import Path

# Running this file puts scripts/ first on sys.path, where scripts/harness.py would
# shadow the harness package. Put the repository root ahead of it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness import HarnessRuntime  # noqa: E402
from observability import SqliteRunStore  # noqa: E402


def load_factory(spec: str):
    module_name, separator, attribute = spec.partition(":")
    if not separator or not module_name or not attribute:
        raise ValueError("--factory must use the form package.module:function")
    factory = getattr(importlib.import_module(module_name), attribute)
    if not callable(factory):
        raise TypeError(f"factory {spec!r} is not callable")
    return factory


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Execute one configured model-cascade run")
    parser.add_argument(
        "--factory", required=True,
        help="Import path package.module:function returning (runtime, request)",
    )
    parser.add_argument(
        "--trace-db", type=Path, default=None,
        help="SQLite file that receives the redacted run trace (lre and cascade paths). "
             "The response JSON carries the stored trace_run_id.",
    )
    args = parser.parse_args(argv)

    runtime = None
    store = None
    try:
        if args.trace_db is not None:
            store = SqliteRunStore(str(args.trace_db))
        candidate, request = load_factory(args.factory)()
        if not isinstance(candidate, HarnessRuntime):
            raise TypeError("factory must return a HarnessRuntime as its first value")
        runtime = candidate
        if store is not None:
            runtime.attach_trace_store(store)
        response = runtime.run(request)
        print(json.dumps(asdict(response), ensure_ascii=False, default=str))
        return 0 if response.status == "success" else 1
    except Exception as exc:
        print(f"harness execution failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
    finally:
        if runtime is not None:
            runtime.close()
        if store is not None:
            store.close()


if __name__ == "__main__":
    raise SystemExit(main())
