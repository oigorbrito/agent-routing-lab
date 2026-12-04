#!/usr/bin/env python3
"""End-to-end example, offline: two sessions, memory, a cascade over simulated HTTP models, traces and metrics.

    python examples/end_to_end/run_example.py --workdir runs/e2e

Session 1 stores a fact in governed memory. Session 2 reopens the memory file,
retrieves the fact with the reference lexical strategy, and includes it in the task
sent to a weak/strong cascade. Both models are local simulators on 127.0.0.1; no
provider, credential or cost is involved. The example prints a summary and exits
non-zero if any expectation fails.

Memory is opt-in: the runtime does not use it by default. This example shows how a
caller composes it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from adapters.http_model import HttpModel, HttpModelConfig  # noqa: E402
from cascade.contracts import RunRequest  # noqa: E402
from cascade.strategies import WeakFirstStrategy  # noqa: E402
from memory import LexicalRetriever, MemoryEntry, SQLiteEkvMemory  # noqa: E402
from observability import SqliteRunStore, compute_metrics, observed_run  # noqa: E402
from simulation.provider import FakeProvider, Success  # noqa: E402

WEAK, STRONG = "sim-weak", "sim-strong"
API_KEY = "example-key-not-a-secret"
QUESTION = "Which storage does the project use for its governed memory?"


def models_for(base_url: str) -> dict[str, HttpModel]:
    common = dict(base_url=base_url, api_key=API_KEY, attempt_timeout_s=2.0, total_timeout_s=10.0,
                  max_attempts=3, backoff_base_s=0.01, backoff_cap_s=0.05)
    return {
        WEAK: HttpModel(HttpModelConfig(model_id=WEAK, estimated_cost=0.01, **common)),
        STRONG: HttpModel(HttpModelConfig(model_id=STRONG, estimated_cost=0.05, **common)),
    }


def session_one(memory_path: Path) -> None:
    memory = SQLiteEkvMemory(str(memory_path))
    try:
        memory.put(MemoryEntry(scope="project", key="storage", value="the project uses sqlite for governed memory",
                               source_ref="session://session-1/turn-4", timestamp=1.0, confidence=0.95))
    finally:
        memory.close()


def session_two(memory_path: Path, trace_path: Path, provider: FakeProvider) -> dict:
    memory = SQLiteEkvMemory(str(memory_path))
    try:
        hits = LexicalRetriever(memory).retrieve("project", QUESTION, k=2, now=2.0)
    finally:
        memory.close()
    context = "; ".join(f"{h.entry.value} [source: {h.entry.source_ref}]" for h in hits)
    provider.script(WEAK, [Success(output="weak-answer", cost=0.01)])
    provider.script(STRONG, [Success(output="strong-answer", cost=0.05)])
    request = RunRequest(task=f"Context: {context}\nQuestion: {QUESTION}", weak_model_id=WEAK,
                         strong_model_id=STRONG, request_id="e2e-session-2", max_calls=4)
    store = SqliteRunStore(str(trace_path))
    try:
        result, run_id = observed_run(models_for(provider.base_url),
                                      WeakFirstStrategy(lambda task, answer: answer.startswith("strong")),
                                      request, store, run_id="e2e-session-2")
        problems = store.verify_trace(run_id)
        metrics = compute_metrics(store)
    finally:
        store.close()
    return {"retrieved": [h.entry.key for h in hits], "status": result.status, "total_cost": result.total_cost,
            "answer": result.final_answer, "trace_problems": problems, "metrics": metrics}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--workdir", type=Path, default=ROOT / "runs" / "e2e")
    args = parser.parse_args(argv)
    workdir = args.workdir
    workdir.mkdir(parents=True, exist_ok=True)
    memory_path = workdir / "memory.sqlite"
    trace_path = workdir / "traces.sqlite"
    for stale in (memory_path, trace_path):
        if stale.exists():
            raise SystemExit(f"refusing to reuse {stale}; choose an empty --workdir")

    session_one(memory_path)
    with FakeProvider(expected_authorization=f"Bearer {API_KEY}") as provider:
        outcome = session_two(memory_path, trace_path, provider)
        requests = len(provider.requests())

    checks = {
        "memory recalled the fact written in session 1": outcome["retrieved"] == ["storage"],
        "cascade completed with the strong answer": outcome["status"] == "success"
        and outcome["answer"] == "strong-answer",
        "cost is the sum of both calls": outcome["total_cost"] is not None
        and abs(outcome["total_cost"] - 0.06) < 1e-9,
        "trace integrity verified": outcome["trace_problems"] == [],
        "both models were called": requests == 2,
    }
    print("end-to-end example (local simulators only; no real provider)")
    print(f"  memory retrieved : {outcome['retrieved']}")
    print(f"  cascade status   : {outcome['status']}  answer={outcome['answer']!r}")
    print(f"  total cost       : {outcome['total_cost']}  (provider-reported per call: 0.01 + 0.05; estimates are not used)")
    print(f"  trace metrics    : success_rate={outcome['metrics']['success_rate']} "
          f"escalation_rate={outcome['metrics']['escalation_rate']} "
          f"calls_per_run={outcome['metrics']['attempted_calls_per_run']}")
    for name, passed in checks.items():
        print(f"  [{'PASS' if passed else 'FAIL'}] {name}")
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
