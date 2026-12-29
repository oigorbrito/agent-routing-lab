"""Structured, redacted, correlated trace of one cascade run.

``observed_run`` executes a ``CascadeEngine`` with wrapped models and strategy.
Decisions, retries and escalations are persisted as they happen. Model calls
are recorded in an attempt ledger, because a model call may run in a worker
thread that the engine abandons after a timeout. A result that arrives after
the run is finalized is discarded and counted, never written into the trace.

Cost and token figures are reported only when the model supplied them:

- ``estimated_cost`` is the model's pre-call estimate.
- ``provider_cost`` is the cost the provider reported in its response.
- Token counts are recorded only when a response reports a non-zero count.
  The model contract defaults missing counts to zero, so a genuine zero is
  stored as unknown. A missing value is never replaced by an invented one.
"""
from __future__ import annotations

import hashlib
import threading
import time
import uuid
from collections.abc import Callable, Mapping

from cascade.contracts import Call, Model, ModelResponse, Retry, RunRequest, RunResult
from cascade.engine import CascadeEngine
from cascade.guard import CancellationToken

from .redact import redact, redact_text
from .store import SqliteRunStore

PREVIEW_CHARS = 2000


class _Attempt:
    __slots__ = ("call_id", "ordinal", "model_id", "tier", "estimated_cost", "outcome",
                 "provider_cost", "cost_source", "input_tokens", "output_tokens",
                 "duration_ms", "error_type", "error_message", "started")

    def __init__(self, call_id, ordinal, model_id, tier, estimated_cost, now):
        self.call_id = call_id
        self.ordinal = ordinal
        self.model_id = model_id
        self.tier = tier
        self.estimated_cost = estimated_cost
        self.outcome = "not_returned"
        self.provider_cost = None
        self.cost_source = None
        self.input_tokens = None
        self.output_tokens = None
        self.duration_ms = None
        self.error_type = None
        self.error_message = None
        self.started = now()


class _Ledger:
    """Thread-safe record of model-call attempts for one run."""

    def __init__(self, store: SqliteRunStore, run_id: str, now: Callable[[], float]) -> None:
        self._store = store
        self._run_id = run_id
        self._now = now
        self._lock = threading.Lock()
        self._attempts: list[_Attempt] = []
        self._closed = False

    def open_attempt(self, model_id: str, tier: str, estimated_cost: float | None) -> _Attempt | None:
        with self._lock:
            if self._closed:
                self._store.count_discarded_event(self._run_id)
                return None
            ordinal = len(self._attempts) + 1
            attempt = _Attempt(f"{self._run_id}:{ordinal}", ordinal, model_id, tier, estimated_cost, self._now)
            self._attempts.append(attempt)
            self._store.append_event(
                self._run_id, "call_started",
                {"ordinal": ordinal, "tier": tier, "estimated_cost": estimated_cost},
                call_id=attempt.call_id, model_id=model_id,
            )
            return attempt

    def succeed(self, attempt: _Attempt, response: ModelResponse) -> None:
        with self._lock:
            if self._closed:
                self._store.count_discarded_event(self._run_id)
                return
            attempt.outcome = "returned"
            attempt.provider_cost = response.cost
            attempt.cost_source = response.cost_source
            if response.input_tokens or response.output_tokens:
                attempt.input_tokens = response.input_tokens
                attempt.output_tokens = response.output_tokens
            attempt.duration_ms = (self._now() - attempt.started) * 1000
            self._store.append_event(
                self._run_id, "call_returned",
                {"ordinal": attempt.ordinal, "provider_cost": response.cost,
                 "cost_source": response.cost_source, "duration_ms": attempt.duration_ms,
                 "output_preview": redact_text(response.output[:PREVIEW_CHARS])},
                call_id=attempt.call_id, model_id=attempt.model_id,
            )

    def fail(self, attempt: _Attempt, exc: BaseException) -> None:
        with self._lock:
            if self._closed:
                self._store.count_discarded_event(self._run_id)
                return
            attempt.outcome = "error"
            attempt.error_type = type(exc).__name__
            attempt.error_message = redact_text(str(exc)[:PREVIEW_CHARS])
            attempt.duration_ms = (self._now() - attempt.started) * 1000
            self._store.append_event(
                self._run_id, "call_failed",
                {"ordinal": attempt.ordinal, "error_type": attempt.error_type,
                 "error_message": attempt.error_message, "duration_ms": attempt.duration_ms},
                call_id=attempt.call_id, model_id=attempt.model_id,
            )

    def close(self) -> list[_Attempt]:
        """Freeze the ledger. Attempts still in flight stay ``not_returned``."""
        with self._lock:
            self._closed = True
            return list(self._attempts)

    def attempts(self) -> list[_Attempt]:
        with self._lock:
            return list(self._attempts)


class _ObservedModel:
    def __init__(self, model: Model, tier: str, ledger: _Ledger) -> None:
        self.model_id = model.model_id
        self.estimated_cost = model.estimated_cost
        self._model = model
        self._tier = tier
        self._ledger = ledger

    def generate(self, task: str) -> ModelResponse:
        attempt = self._ledger.open_attempt(self.model_id, self._tier, self.estimated_cost)
        try:
            response = self._model.generate(task)
        except BaseException as exc:
            if attempt is not None:
                self._ledger.fail(attempt, exc)
            raise
        if attempt is not None and isinstance(response, ModelResponse):
            self._ledger.succeed(attempt, response)
        return response


class _ObservedStrategy:
    def __init__(self, strategy, request: RunRequest, store: SqliteRunStore, run_id: str,
                 ledger: _Ledger, counters: dict[str, int]) -> None:
        self._strategy = strategy
        self._request = request
        self._store = store
        self._run_id = run_id
        self._ledger = ledger
        self._counters = counters

    def decide(self, context):
        try:
            action = self._strategy.decide(context)
        except Exception as exc:
            self._store.append_event(self._run_id, "strategy_failed", {
                "error_type": type(exc).__name__,
                "error_message": redact_text(str(exc)[:PREVIEW_CHARS]),
            })
            raise
        kind = type(action).__name__
        model_id = getattr(action, "model_id", None)
        reason = redact_text(str(getattr(action, "reason", ""))[:PREVIEW_CHARS])
        self._store.append_event(self._run_id, "decision",
                                 {"action": kind, "model_id": model_id, "reason": reason},
                                 model_id=model_id)
        if isinstance(action, Retry):
            self._counters["retry"] += 1
            self._store.append_event(self._run_id, "retry", {"model_id": model_id, "reason": reason},
                                     model_id=model_id)
        if isinstance(action, (Call, Retry)) and model_id == self._request.strong_model_id:
            attempts = self._ledger.attempts()
            if attempts and attempts[-1].tier == "weak":
                self._counters["escalation"] += 1
                self._store.append_event(self._run_id, "escalation", {
                    "from_model_id": attempts[-1].model_id, "to_model_id": model_id,
                }, model_id=model_id)
        return action


def _task_fingerprint(task: str) -> tuple[str, int]:
    return hashlib.sha256(task.encode("utf-8")).hexdigest(), len(task)


def observed_run(
    models: Mapping[str, Model],
    strategy,
    request: RunRequest,
    store: SqliteRunStore,
    *,
    run_id: str | None = None,
    monotonic: Callable[[], float] = time.monotonic,
    cancel: CancellationToken | None = None,
) -> tuple[RunResult, str]:
    """Execute one run and persist its redacted trace. Returns ``(result, run_id)``.

    ``monotonic`` is injectable so that durations are reproducible in fixtures.
    ``cancel`` is forwarded to the engine unchanged.
    """
    run_id = run_id or uuid.uuid4().hex
    task_sha256, task_chars = _task_fingerprint(request.task)
    store.begin_run(run_id, request_id=request.request_id, weak_model_id=request.weak_model_id,
                    strong_model_id=request.strong_model_id, task_sha256=task_sha256,
                    task_chars=task_chars)
    store.append_event(run_id, "run_started", {
        "request_id": request.request_id,
        "weak_model_id": request.weak_model_id,
        "strong_model_id": request.strong_model_id,
        "max_calls": request.max_calls, "max_depth": request.max_depth,
        "max_cost": request.max_cost, "max_elapsed_ms": request.max_elapsed_ms,
        "metadata": dict(request.metadata),
    })

    ledger = _Ledger(store, run_id, monotonic)
    counters = {"retry": 0, "escalation": 0}
    tiers = {request.weak_model_id: "weak", request.strong_model_id: "strong"}
    wrapped = {mid: _ObservedModel(model, tiers.get(mid, "other"), ledger) for mid, model in models.items()}
    observed_strategy = _ObservedStrategy(strategy, request, store, run_id, ledger, counters)

    started = monotonic()
    try:
        result = CascadeEngine(wrapped, observed_strategy).run(request, cancel)
    except Exception as exc:
        attempts = ledger.close()
        _finalize(store, run_id, attempts, counters, status="failed",
                  reason=f"engine rejected the run: {type(exc).__name__}: {exc}",
                  final_answer=None, total_cost=None, elapsed_ms=(monotonic() - started) * 1000,
                  answered=0)
        raise
    # Run latency is measured here, with the injected clock, so it is reproducible in fixtures.
    elapsed_ms = (monotonic() - started) * 1000
    attempts = ledger.close()
    _finalize(store, run_id, attempts, counters, status=result.status, reason=result.reason,
              final_answer=result.final_answer, total_cost=result.total_cost,
              elapsed_ms=elapsed_ms, answered=len(result.calls))
    return result, run_id


def _finalize(store, run_id, attempts, counters, *, status, reason, final_answer, total_cost,
              elapsed_ms, answered) -> None:
    for attempt in attempts:
        store.record_call(run_id, {
            "call_id": attempt.call_id, "ordinal": attempt.ordinal, "model_id": attempt.model_id,
            "tier": attempt.tier, "outcome": attempt.outcome,
            "estimated_cost": attempt.estimated_cost, "provider_cost": attempt.provider_cost,
            "cost_source": attempt.cost_source, "input_tokens": attempt.input_tokens,
            "output_tokens": attempt.output_tokens, "duration_ms": attempt.duration_ms,
            "error_type": attempt.error_type,
        })
    estimates = [a.estimated_cost for a in attempts]
    estimated_total = None if not attempts or any(e is None for e in estimates) else float(sum(estimates))
    returned = [a for a in attempts if a.outcome == "returned"]
    tokens_known = bool(returned) and all(a.input_tokens is not None for a in returned)
    store.finish_run(run_id, {
        "status": status,
        "reason": reason,
        "final_answer": final_answer,
        "total_cost": total_cost,
        "estimated_total_cost": estimated_total,
        "elapsed_ms": elapsed_ms,
        "attempted_calls": len(attempts),
        "answered_calls": answered,
        "retry_count": counters["retry"],
        "escalation_count": counters["escalation"],
        "input_tokens": sum(a.input_tokens for a in returned) if tokens_known else None,
        "output_tokens": sum(a.output_tokens for a in returned) if tokens_known else None,
    })
