"""Operational metrics computed from the persisted trace store.

Rates and per-run averages use complete runs only. Open and interrupted runs
are counted separately, because their outcome is not known. A metric whose
inputs are missing for a run is reported with its own ``*_known_runs`` count,
and it is never filled with a guessed value.
"""
from __future__ import annotations

from typing import Any

from .store import SqliteRunStore

# Status values that count as success. "completed" is the pre-#44 vocabulary.
SUCCESS_STATUSES = ("success", "completed")
FAILURE_STATUSES = ("failed",)


def _mean(values: list[float]) -> float | None:
    return sum(values) / len(values) if values else None


def compute_metrics(store: SqliteRunStore) -> dict[str, Any]:
    runs = store.runs()
    complete = [r for r in runs if r["trace_state"] == "complete"]
    total = len(complete)

    def count(predicate) -> int:
        return sum(1 for r in complete if predicate(r))

    success = count(lambda r: r["status"] in SUCCESS_STATUSES)
    failed = count(lambda r: r["status"] in FAILURE_STATUSES)
    escalated = count(lambda r: (r["escalation_count"] or 0) > 0)

    provider_costs = [r["total_cost"] for r in complete if r["total_cost"] is not None]
    estimated_costs = [r["estimated_total_cost"] for r in complete if r["estimated_total_cost"] is not None]
    token_runs = [r for r in complete if r["input_tokens"] is not None and r["output_tokens"] is not None]
    latencies = [r["elapsed_ms"] for r in complete if r["elapsed_ms"] is not None]

    by_status: dict[str, int] = {}
    for run in complete:
        by_status[run["status"]] = by_status.get(run["status"], 0) + 1

    per_model: dict[str, dict[str, Any]] = {}
    for run in complete:
        for call in store.calls(run["run_id"]):
            entry = per_model.setdefault(call["model_id"], {"attempts": 0, "returned": 0, "_durations": []})
            entry["attempts"] += 1
            if call["outcome"] == "returned":
                entry["returned"] += 1
            if call["duration_ms"] is not None:
                entry["_durations"].append(call["duration_ms"])
    for entry in per_model.values():
        durations = entry.pop("_durations")
        entry["mean_duration_ms"] = _mean(durations)
        entry["timed_calls"] = len(durations)

    def rate(n: int) -> float | None:
        return n / total if total else None

    return {
        "total_runs": total,
        "open_runs": sum(1 for r in runs if r["trace_state"] == "open"),
        "interrupted_runs": sum(1 for r in runs if r["trace_state"] == "interrupted"),
        "by_status": dict(sorted(by_status.items())),
        "success_rate": rate(success),
        "failure_rate": rate(failed),
        "escalation_rate": rate(escalated),
        "attempted_calls_per_run": _mean([float(r["attempted_calls"]) for r in complete]),
        "provider_cost_per_run": _mean(provider_costs),
        "provider_cost_known_runs": len(provider_costs),
        "estimated_cost_per_run": _mean(estimated_costs),
        "estimated_cost_known_runs": len(estimated_costs),
        "tokens_per_run": _mean([float(r["input_tokens"] + r["output_tokens"]) for r in token_runs]),
        "tokens_known_runs": len(token_runs),
        "mean_run_latency_ms": _mean(latencies),
        "latency_known_runs": len(latencies),
        "per_model": dict(sorted(per_model.items())),
    }
