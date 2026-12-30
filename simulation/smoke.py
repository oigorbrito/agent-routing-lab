"""Reproducible end-to-end smoke test of the harness against the local simulator.

Every scenario starts a local scripted provider on 127.0.0.1, runs the real
``CascadeEngine`` with real ``HttpModel`` adapters pointed at it, and compares
the outcome with an explicit expectation. Nothing here contacts a real
provider: the results describe the harness against the simulator only.

Usage::

    python scripts/smoke_integration.py                # all scenarios
    python scripts/smoke_integration.py --report out.json --only rate_limited_then_ok

The exit code is 0 only when every expectation is met.
"""
from __future__ import annotations

import argparse
import json
import socket
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from adapters.http_model import HttpModel, HttpModelConfig
from cascade.contracts import RunRequest
from cascade.engine import CascadeEngine
from cascade.strategies import WeakFirstStrategy
from simulation.provider import Drop, FakeProvider, Hang, Respond, Step, Success

WEAK, STRONG = "sim-weak", "sim-strong"
API_KEY = "sim-key-not-a-secret"
RETRY_AFTER_NOW = (("Retry-After", "0"),)


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    weak: list[Step] = field(default_factory=list)
    strong: list[Step] = field(default_factory=list)
    expected_status: str = "success"
    expected_reason: str | None = None
    expected_requests: dict[str, int] = field(default_factory=dict)
    total_cost_known: bool | None = None
    request: dict[str, Any] = field(default_factory=dict)
    provider_key: str = API_KEY
    unreachable: bool = False
    attempt_timeout_s: float = 2.0


def _accept_strong_only(task: str, answer: str) -> bool:
    return answer.startswith("strong")


SCENARIOS: tuple[Scenario, ...] = (
    Scenario(
        name="happy_path_escalation",
        description="weak answer rejected by the verifier, strong answer accepted",
        weak=[Success(output="weak-answer", cost=0.01)],
        strong=[Success(output="strong-answer", cost=0.05)],
        expected_status="success",
        expected_requests={WEAK: 1, STRONG: 1},
        total_cost_known=True,
    ),
    Scenario(
        name="auth_rejected",
        description="endpoint rejects the key with HTTP 401; no retry",
        weak=[Success()],
        expected_status="failed",
        expected_reason="ProviderAuthError",
        expected_requests={WEAK: 1},
        provider_key="some-other-key",
    ),
    Scenario(
        name="rate_limited_then_ok",
        description="HTTP 429 once, then success; cost becomes unknown after a failed attempt",
        weak=[Respond(429, b'{"error":"slow down"}', RETRY_AFTER_NOW), Success(output="strong-answer", cost=0.02)],
        expected_status="success",
        expected_requests={WEAK: 2},
        total_cost_known=False,
    ),
    Scenario(
        name="server_error_exhausted",
        description="HTTP 500 on every attempt; retries stop at the attempt limit",
        weak=[Respond(500)] * 3,
        expected_status="failed",
        expected_reason="RetryBudgetExceeded",
        expected_requests={WEAK: 3},
    ),
    Scenario(
        name="unavailable_connection_dropped",
        description="provider closes the connection without a response on every attempt",
        weak=[Drop(), Drop(), Drop()],
        expected_status="failed",
        expected_reason="RetryBudgetExceeded",
        expected_requests={WEAK: 3},
    ),
    Scenario(
        name="provider_unreachable",
        description="nothing listens on the configured address",
        expected_status="failed",
        expected_reason="RetryBudgetExceeded",
        unreachable=True,
        attempt_timeout_s=0.3,
    ),
    Scenario(
        name="malformed_json",
        description="HTTP 200 with a body that is not JSON",
        weak=[Respond(200, b"this is not json")],
        expected_status="failed",
        expected_reason="MalformedResponse",
        expected_requests={WEAK: 1},
    ),
    Scenario(
        name="malformed_cost",
        description="HTTP 200 with a cost that is a string",
        weak=[Success(cost="free")],
        expected_status="failed",
        expected_reason="MalformedResponse",
        expected_requests={WEAK: 1},
    ),
    Scenario(
        name="engine_call_timeout",
        description="provider never answers; the per-call timeout ends the run",
        weak=[],  # the hang is installed at run time, because it needs a release event
        expected_status="timeout",
        expected_reason="per-call timeout",
        expected_requests={WEAK: 1},
        request={"call_timeout_ms": 300},
    ),
    Scenario(
        name="partial_failure_during_escalation",
        description="weak answer is rejected; the strong tier then fails on every attempt",
        weak=[Success(output="weak-answer", cost=0.01)],
        strong=[Respond(500)] * 3,
        expected_status="failed",
        expected_reason="RetryBudgetExceeded",
        expected_requests={WEAK: 1, STRONG: 3},
        total_cost_known=False,
    ),
)


def _closed_port_url() -> str:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    return f"http://127.0.0.1:{port}"


def run_scenario(scenario: Scenario, trace_store=None) -> dict[str, Any]:
    import threading

    release = threading.Event()
    provider: FakeProvider | None = None
    if scenario.unreachable:
        base_url = _closed_port_url()  # no server exists at this address
    else:
        provider = FakeProvider(expected_authorization=f"Bearer {scenario.provider_key}")
        provider.__enter__()
        base_url = provider.base_url
    try:
        weak_steps: list[Step] = list(scenario.weak)
        if scenario.name == "engine_call_timeout":
            weak_steps = [Hang(release)]
        if provider is not None:
            provider.script(WEAK, weak_steps)
            provider.script(STRONG, list(scenario.strong))

        common: dict[str, Any] = dict(base_url=base_url, api_key=API_KEY, attempt_timeout_s=scenario.attempt_timeout_s,
                      total_timeout_s=max(10.0, scenario.attempt_timeout_s * 3),
                      max_attempts=3, backoff_base_s=0.01, backoff_cap_s=0.05)
        models = {
            WEAK: HttpModel(HttpModelConfig(model_id=WEAK, estimated_cost=0.01, **common)),
            STRONG: HttpModel(HttpModelConfig(model_id=STRONG, estimated_cost=0.05, **common)),
        }
        request = RunRequest(task="smoke task", weak_model_id=WEAK, strong_model_id=STRONG,
                             request_id=scenario.name, max_calls=4, max_depth=2, **scenario.request)
        started = time.monotonic()
        strategy = WeakFirstStrategy(_accept_strong_only)
        if trace_store is None:
            result = CascadeEngine(models, strategy).run(request)
        else:
            from observability import observed_run
            result, _ = observed_run(models, strategy, request, trace_store, run_id=f"smoke-{scenario.name}")
        duration_ms = (time.monotonic() - started) * 1000
        provider_requests = ({m: len(provider.requests(m)) for m in (WEAK, STRONG)}
                             if provider is not None else {WEAK: 0, STRONG: 0})
    finally:
        release.set()
        if provider is not None:
            provider.__exit__(None, None, None)
    return _report(scenario, result, duration_ms, provider_requests)


def _report(scenario: Scenario, result, duration_ms: float, provider_requests: dict[str, int]) -> dict[str, Any]:
    checks = {
        "status": result.status == scenario.expected_status,
        "reason": scenario.expected_reason is None or scenario.expected_reason in result.reason,
        "provider_requests": all(provider_requests.get(m) == n for m, n in scenario.expected_requests.items())
        if scenario.expected_requests else True,
        "total_cost_known": scenario.total_cost_known is None
        or (result.total_cost is not None) == scenario.total_cost_known,
    }
    return {
        "scenario": scenario.name,
        "description": scenario.description,
        "status": result.status,
        "expected_status": scenario.expected_status,
        "reason": result.reason,
        "duration_ms": round(duration_ms, 3),
        "total_cost": result.total_cost,
        "provider_requests": provider_requests,
        "checks": checks,
        "passed": all(checks.values()),
        "evidence": "local simulator; not a real provider",
    }


def run_all(only: list[str] | None = None, trace_store=None) -> list[dict[str, Any]]:
    selected = [s for s in SCENARIOS if not only or s.name in only]
    if only and len(selected) != len(only):
        missing = sorted(set(only) - {s.name for s in SCENARIOS})
        raise SystemExit(f"unknown scenario(s): {', '.join(missing)}")
    return [run_scenario(s, trace_store) for s in selected]


def render(rows: list[dict[str, Any]]) -> str:
    header = f"{'scenario':34} {'status':11} {'expected':11} {'ms':>9}  result  reason"
    lines = [header, "-" * len(header)]
    for row in rows:
        lines.append(f"{row['scenario']:34} {row['status']:11} {row['expected_status']:11} "
                     f"{row['duration_ms']:9.1f}  {'PASS' if row['passed'] else 'FAIL':6}  {row['reason'][:70]}")
    passed = sum(1 for row in rows if row["passed"])
    lines.append(f"\n{passed}/{len(rows)} scenarios met their expectation (local simulator, no real provider)")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Offline end-to-end smoke test against a local simulator.")
    parser.add_argument("--report", type=Path, help="write a JSON report to this path")
    parser.add_argument("--only", action="append", help="run only the named scenario (repeatable)")
    parser.add_argument("--trace-db", type=Path,
                        help="persist a redacted trace per scenario in a NEW SQLite file and report metrics")
    args = parser.parse_args(argv)

    trace_store = None
    if args.trace_db is not None:
        if args.trace_db.exists():
            raise SystemExit(f"refusing to append to an existing trace database: {args.trace_db}")
        from observability import SqliteRunStore
        args.trace_db.parent.mkdir(parents=True, exist_ok=True)
        trace_store = SqliteRunStore(str(args.trace_db))
    try:
        rows = run_all(args.only, trace_store)
        trace_summary = None
        if trace_store is not None:
            from observability import compute_metrics
            problems = {run["run_id"]: trace_store.verify_trace(run["run_id"]) for run in trace_store.runs()}
            problems = {run_id: found for run_id, found in problems.items() if found}
            if problems:
                print(f"TRACE INTEGRITY PROBLEMS: {problems}", file=sys.stderr)
                return 1
            trace_summary = compute_metrics(trace_store)
    finally:
        if trace_store is not None:
            trace_store.close()

    print(render(rows))
    if trace_summary is not None:
        print(f"\ntraces: {trace_summary['total_runs']} runs persisted, integrity verified; "
              f"by_status={trace_summary['by_status']}")
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        payload = {"scenarios": rows, "all_passed": all(r["passed"] for r in rows)}
        if trace_summary is not None:
            payload["trace_metrics"] = trace_summary
        args.report.write_text(json.dumps(payload, indent=2, sort_keys=True) + chr(10),
                               encoding="utf-8", newline=chr(10))
    return 0 if all(row["passed"] for row in rows) else 1


if __name__ == "__main__":
    sys.exit(main())
