#!/usr/bin/env python3
"""Generate the reproducible sample trace and metrics shipped in this directory.

Everything is deterministic: run ids, the store clock and the monotonic clock
are fixed, and all models are offline fixtures. Running the script again must
reproduce the committed files byte for byte (see tests/test_observability_example.py).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from cascade.contracts import Accept, Call, RunRequest  # noqa: E402
from cascade.testing import FakeModel  # noqa: E402
from observability import SqliteRunStore, compute_metrics, observed_run  # noqa: E402

HERE = Path(__file__).resolve().parent


class Scripted:
    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, context):
        return self.actions.pop(0)


def fixed_clock():
    counter = iter(range(1, 1_000_000))
    return lambda: f"2026-01-01T00:00:{next(counter):06d}Z"


def fixed_monotonic(step_ms=2.0):
    ticks = iter(range(0, 1_000_000))
    return lambda: next(ticks) * step_ms / 1000.0


def build_store() -> SqliteRunStore:
    store = SqliteRunStore(":memory:", clock=fixed_clock())
    mono = fixed_monotonic()

    # 1. Weak answer rejected, escalated, accepted. Provider reports costs.
    observed_run(
        {"weak": FakeModel("weak", ["draft"], estimated_cost=0.02, actual_cost=0.015),
         "strong": FakeModel("strong", ["final"], estimated_cost=0.10, actual_cost=0.09)},
        _verifier_strategy(lambda answer: answer == "final"),
        RunRequest(task="Summarise the quarterly report.", weak_model_id="weak",
                   strong_model_id="strong", request_id="sample-escalated", max_calls=3),
        store, run_id="run-escalated", monotonic=mono,
    )

    # 2. Provider error whose message contains a credential: the message is redacted.
    class FailingModel(FakeModel):
        def generate(self, task):
            self.calls += 1
            raise RuntimeError("upstream rejected request, api_key=EXAMPLE-NOT-A-REAL-KEY")

    observed_run(
        {"weak": FailingModel("weak", [], estimated_cost=0.02),
         "strong": FakeModel("strong", ["unused"], estimated_cost=0.10)},
        Scripted([Call("weak", "first attempt")]),
        RunRequest(task="Contact the customer at client@example.com", weak_model_id="weak",
                   strong_model_id="strong", request_id="sample-failed"),
        store, run_id="run-failed", monotonic=mono,
    )

    # 3. Budget stops the run before a second call. Costs are fully known.
    observed_run(
        {"weak": FakeModel("weak", ["first", "second"], estimated_cost=0.05, actual_cost=0.05),
         "strong": FakeModel("strong", ["x"], estimated_cost=0.10)},
        Scripted([Call("weak", "try"), Call("weak", "again")]),
        RunRequest(task="Classify the ticket.", weak_model_id="weak", strong_model_id="strong",
                   request_id="sample-budget", max_calls=1),
        store, run_id="run-budget", monotonic=mono,
    )
    return store


def _verifier_strategy(accepts):
    from cascade.strategies import WeakFirstStrategy
    return WeakFirstStrategy(lambda task, answer: accepts(answer))


def main() -> int:
    with build_store() as store:
        return _write_outputs(store)


def _write_outputs(store: SqliteRunStore) -> int:
    store.export_jsonl(HERE / "sample_trace.jsonl")
    with open(HERE / "sample_metrics.json", "w", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(compute_metrics(store), indent=2, sort_keys=True, default=str) + "\n")
    problems = {run["run_id"]: store.verify_trace(run["run_id"]) for run in store.runs()}
    if any(problems.values()):
        print(problems, file=sys.stderr)
        return 1
    print(f"wrote {HERE / 'sample_trace.jsonl'} and {HERE / 'sample_metrics.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
