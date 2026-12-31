"""Deterministic orchestration and central budget enforcement.

Every run ends in exactly one terminal state from ``TERMINAL_STATUSES``. No
model call starts after the caller cancels, after a budget is exhausted, or
after a terminal decision. Each model call runs under ``invoke_guarded``, so a
time limit or cancellation is enforced even when the provider hangs.
"""
from __future__ import annotations

from decimal import Decimal
import math
import time
from collections.abc import Mapping

from .contracts import (
    Abort, Accept, Call, DecisionContext, Model, ModelCall, ModelResponse, Retry,
    RunRequest, RunResult, Strategy, TraceEvent,
)
from .guard import CancellationToken, invoke_guarded


class CascadeEngine:
    """Execute strategy decisions while retaining exclusive lifecycle control."""

    def __init__(self, models: Mapping[str, Model], strategy: Strategy) -> None:
        if not models:
            raise ValueError("at least one model must be registered")
        if any(key != model.model_id for key, model in models.items()):
            raise ValueError("model registry keys must match model.model_id")
        self._models = dict(models)
        self._strategy = strategy

    def run(self, request: RunRequest, cancel: CancellationToken | None = None) -> RunResult:
        allowed = (request.weak_model_id, request.strong_model_id)
        missing = [model_id for model_id in allowed if model_id not in self._models]
        if missing:
            raise ValueError(f"unregistered model(s): {', '.join(missing)}")
        if request.call_timeout_ms is not None and request.call_timeout_ms <= 0:
            raise ValueError("call_timeout_ms must be positive")

        token = cancel if cancel is not None else CancellationToken()
        started = time.monotonic()
        calls: list[ModelCall] = []
        trace: list[TraceEvent] = []
        state = _RunState(spent_cost=0.0, cost_known=True)

        def elapsed() -> float:
            return (time.monotonic() - started) * 1000

        def emit(event: str, model_id=None, reason_text="", output=None, cost=None) -> None:
            trace.append(TraceEvent(len(trace) + 1, event, model_id, reason_text, output, cost))

        try:
            status, reason, final_answer = self._loop(request, allowed, calls, emit, state, token, elapsed)
        except Exception as exc:  # engine defect: still finish with an explicit terminal state
            status, reason, final_answer = "failed", f"engine error: {type(exc).__name__}: {exc}", None

        total_cost = state.spent_cost if state.cost_known else None
        emit("terminal", reason_text=reason)
        return RunResult(
            request_id=request.request_id, status=status, final_answer=final_answer,
            calls=tuple(calls), trace=tuple(trace), total_cost=total_cost,
            elapsed_ms=elapsed(), reason=reason,
        )

    def _loop(self, request, allowed, calls, emit, state, token, elapsed):
        while True:
            if token.cancelled:
                emit("cancelled", reason_text="cancelled before next decision")
                return "aborted", "cancelled by caller before next decision", None

            elapsed_now = elapsed()
            context = DecisionContext(
                request, allowed, tuple(calls), state.spent_cost, state.cost_known, elapsed_now
            )
            try:
                action = self._strategy.decide(context)
            except Exception as exc:
                reason = f"strategy failed: {type(exc).__name__}: {exc}"
                emit("failure", reason_text=reason)
                return "failed", reason, None
            emit("decision", getattr(action, "model_id", None), getattr(action, "reason", ""))

            if isinstance(action, Accept):
                if not calls:
                    reason = "strategy accepted without a model result"
                    emit("failure", reason_text=reason)
                    return "failed", reason, None
                return "success", action.reason, calls[-1].output
            if isinstance(action, Abort):
                return "aborted", action.reason, None
            if not isinstance(action, (Call, Retry)):
                reason = f"unsupported strategy action: {type(action).__name__}"
                emit("failure", reason_text=reason)
                return "failed", reason, None

            model_id = action.model_id
            if model_id not in allowed or model_id not in self._models:
                reason = f"strategy selected unavailable model: {model_id}"
                emit("failure", model_id, reason)
                return "failed", reason, None
            if len(calls) >= request.max_calls:
                reason = "maximum model calls reached"
                emit("budget_exhausted", model_id, reason)
                return "inconclusive", reason, None

            previous_depth = calls[-1].depth if calls else 0
            depth = previous_depth if calls and calls[-1].model_id == model_id else previous_depth + 1
            if depth > request.max_depth:
                reason = "maximum cascade depth reached"
                emit("budget_exhausted", model_id, reason)
                return "inconclusive", reason, None

            # The decision itself may take time (a verifier, a router), so the
            # remaining budget is measured again before the next call starts.
            elapsed_now = elapsed()
            if request.max_elapsed_ms is not None and elapsed_now >= request.max_elapsed_ms:
                reason = "elapsed-time budget exhausted before model call"
                emit("budget_exhausted", model_id, reason)
                return "inconclusive", reason, None

            prompt = request.task
            if isinstance(action, Call) and action.task is not None:
                if not isinstance(action.task, str) or not action.task.strip():
                    reason = f"strategy supplied an empty prompt for {model_id}"
                    emit("failure", model_id, reason)
                    return "failed", reason, None
                prompt = action.task

            model = self._models[model_id]
            estimate = model.estimated_cost
            if request.max_cost is not None:
                if estimate is None:
                    reason = f"cannot enforce cost budget: no estimate for {model_id}"
                    emit("budget_exhausted", model_id, reason)
                    return "inconclusive", reason, None
                if not math.isfinite(estimate) or estimate < 0:
                    reason = f"invalid estimated cost for {model_id}"
                    emit("failure", model_id, reason)
                    return "failed", reason, None
                if state.spent_cost + estimate > request.max_cost:
                    reason = f"estimated cost for {model_id} exceeds remaining budget"
                    emit("budget_exhausted", model_id, reason)
                    return "inconclusive", reason, None

            timeout_ms, timeout_scope = _effective_timeout(request, elapsed_now)
            if timeout_ms is not None and timeout_ms <= 0:
                reason = "elapsed-time budget exhausted before model call"
                emit("timeout", model_id, reason)
                return "timeout", reason, None

            outcome = invoke_guarded(
                lambda bound=model, text=prompt: bound.generate(text), timeout_ms=timeout_ms, token=token
            )
            if outcome.kind == "cancelled":
                # A started provider request may still complete: its cost is unknown and its result is discarded.
                state.cost_known = state.cost_known and not outcome.started
                reason = f"cancelled by caller during model call to {model_id}"
                emit("cancelled", model_id, reason)
                return "aborted", reason, None
            if outcome.kind == "timeout":
                state.cost_known = False
                reason = f"model call to {model_id} exceeded {timeout_scope}"
                emit("timeout", model_id, reason)
                return "timeout", reason, None
            if outcome.kind == "error":
                error = outcome.error
                # A failed request may still have been charged: its cost is unknown, not zero.
                state.cost_known = False
                reason = f"model {model_id} failed: {type(error).__name__}: {error}"
                emit("failure", model_id, reason)
                return "failed", reason, None

            response = outcome.value
            if not isinstance(response, ModelResponse):
                # The provider was called and returned something unusable: its cost is unknown.
                state.cost_known = False
                reason = f"model {model_id} returned an invalid response type"
                emit("failure", model_id, reason)
                return "failed", reason, None

            call = ModelCall(
                model_id=model_id, output=response.output, depth=depth,
                input_tokens=response.input_tokens, output_tokens=response.output_tokens,
                cost=response.cost, cost_source=response.cost_source,
                duration_ms=response.duration_ms,
            )
            calls.append(call)
            emit("model_call", model_id, action.reason, response.output, response.cost)
            if response.cost is None:
                state.cost_known = False
            else:
                state.add_cost(response.cost)
            if request.max_cost is not None and (not state.cost_known or state.spent_cost > request.max_cost):
                reason = "actual cost is unknown or exceeded the configured budget"
                emit("budget_exhausted", model_id, reason)
                return "inconclusive", reason, None
            if request.max_elapsed_ms is not None and elapsed() > request.max_elapsed_ms:
                reason = "model call exceeded the elapsed-time budget"
                emit("budget_exhausted", model_id, reason)
                return "inconclusive", reason, None


class _RunState:
    """Mutable per-run accounting; never shared between runs."""

    def __init__(self, spent_cost: float, cost_known: bool) -> None:
        self.spent_cost = spent_cost
        self.cost_known = cost_known
        self._exact = Decimal(str(spent_cost))

    def add_cost(self, cost: float) -> None:
        # Sum the decimal values the providers reported (as provider_guard does), so
        # 0.01 + 0.05 totals 0.06 rather than the binary-float 0.060000000000000005.
        self._exact += Decimal(str(cost))
        self.spent_cost = float(self._exact)


def _effective_timeout(request: RunRequest, elapsed_now: float) -> tuple[float | None, str]:
    """Return the tighter of the per-call timeout and the remaining run time."""
    candidates: list[tuple[float, str]] = []
    if request.call_timeout_ms is not None:
        candidates.append((request.call_timeout_ms, "the per-call timeout"))
    if request.max_elapsed_ms is not None:
        candidates.append((request.max_elapsed_ms - elapsed_now, "the run elapsed-time budget"))
    if not candidates:
        return None, "no time limit"
    return min(candidates, key=lambda item: item[0])
