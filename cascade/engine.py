"""Deterministic orchestration and central budget enforcement."""
from __future__ import annotations

import math
import time
from collections.abc import Mapping

from .contracts import (
    Abort, Accept, Call, DecisionContext, Model, ModelCall, ModelResponse, Retry,
    RunRequest, RunResult, Strategy, TraceEvent,
)


class CascadeEngine:
    """Execute strategy decisions while retaining exclusive lifecycle control."""

    def __init__(self, models: Mapping[str, Model], strategy: Strategy) -> None:
        if not models:
            raise ValueError("at least one model must be registered")
        if any(key != model.model_id for key, model in models.items()):
            raise ValueError("model registry keys must match model.model_id")
        self._models = dict(models)
        self._strategy = strategy

    def run(self, request: RunRequest) -> RunResult:
        allowed = (request.weak_model_id, request.strong_model_id)
        missing = [model_id for model_id in allowed if model_id not in self._models]
        if missing:
            raise ValueError(f"unregistered model(s): {', '.join(missing)}")

        started = time.monotonic()
        calls: list[ModelCall] = []
        trace: list[TraceEvent] = []
        spent_cost = 0.0
        cost_known = True
        final_answer = None
        status = "failed"
        reason = "strategy did not terminate"

        def elapsed() -> float:
            return (time.monotonic() - started) * 1000

        def emit(event: str, model_id=None, reason_text="", output=None, cost=None) -> None:
            trace.append(TraceEvent(len(trace) + 1, event, model_id, reason_text, output, cost))

        while True:
            elapsed_now = elapsed()
            context = DecisionContext(
                request, allowed, tuple(calls), spent_cost, cost_known, elapsed_now
            )
            try:
                action = self._strategy.decide(context)
            except Exception as exc:
                status, reason = "failed", f"strategy failed: {type(exc).__name__}: {exc}"
                emit("failure", reason_text=reason)
                break
            emit("decision", getattr(action, "model_id", None), getattr(action, "reason", ""))

            if isinstance(action, Accept):
                if not calls:
                    status, reason = "failed", "strategy accepted without a model result"
                else:
                    status, reason = "completed", action.reason
                    final_answer = calls[-1].output
                break
            if isinstance(action, Abort):
                status, reason = "aborted", action.reason
                break
            if not isinstance(action, (Call, Retry)):
                status, reason = "failed", f"unsupported strategy action: {type(action).__name__}"
                emit("failure", reason_text=reason)
                break

            model_id = action.model_id
            if model_id not in allowed or model_id not in self._models:
                status, reason = "failed", f"strategy selected unavailable model: {model_id}"
                emit("failure", model_id, reason)
                break
            if len(calls) >= request.max_calls:
                status, reason = "budget_exhausted", "maximum model calls reached"
                emit("budget_exhausted", model_id, reason)
                break

            previous_depth = calls[-1].depth if calls else 0
            depth = previous_depth if calls and calls[-1].model_id == model_id else previous_depth + 1
            if depth > request.max_depth:
                status, reason = "budget_exhausted", "maximum cascade depth reached"
                emit("budget_exhausted", model_id, reason)
                break

            if request.max_elapsed_ms is not None and elapsed_now >= request.max_elapsed_ms:
                status, reason = "budget_exhausted", "elapsed-time budget exhausted before model call"
                emit("budget_exhausted", model_id, reason)
                break

            model = self._models[model_id]
            estimate = model.estimated_cost
            if request.max_cost is not None:
                if estimate is None:
                    status, reason = "budget_exhausted", f"cannot enforce cost budget: no estimate for {model_id}"
                    emit("budget_exhausted", model_id, reason)
                    break
                if not math.isfinite(estimate) or estimate < 0:
                    status, reason = "failed", f"invalid estimated cost for {model_id}"
                    emit("failure", model_id, reason)
                    break
                if spent_cost + estimate > request.max_cost:
                    status, reason = "budget_exhausted", f"estimated cost for {model_id} exceeds remaining budget"
                    emit("budget_exhausted", model_id, reason)
                    break

            try:
                response = model.generate(request.task)
            except Exception as exc:
                # A failed request may still have been charged: its cost is unknown, not zero.
                cost_known = False
                status, reason = "failed", f"model {model_id} failed: {type(exc).__name__}: {exc}"
                emit("failure", model_id, reason)
                break

            if not isinstance(response, ModelResponse):
                # The provider was called and returned something unusable: its cost is unknown.
                cost_known = False
                status, reason = "failed", f"model {model_id} returned an invalid response type"
                emit("failure", model_id, reason)
                break

            call = ModelCall(
                model_id=model_id, output=response.output, depth=depth,
                input_tokens=response.input_tokens, output_tokens=response.output_tokens,
                cost=response.cost, cost_source=response.cost_source,
                duration_ms=response.duration_ms,
            )
            calls.append(call)
            emit("model_call", model_id, action.reason, response.output, response.cost)
            if response.cost is None:
                cost_known = False
            else:
                spent_cost += response.cost
            if request.max_cost is not None and (not cost_known or spent_cost > request.max_cost):
                status, reason = "budget_exhausted", "actual cost is unknown or exceeded the configured budget"
                emit("budget_exhausted", model_id, reason)
                break
            if request.max_elapsed_ms is not None and elapsed() > request.max_elapsed_ms:
                status, reason = "budget_exhausted", "model call exceeded the elapsed-time budget"
                emit("budget_exhausted", model_id, reason)
                break

        total_cost = spent_cost if cost_known else None
        emit("terminal", reason_text=reason)
        return RunResult(
            request_id=request.request_id, status=status, final_answer=final_answer,
            calls=tuple(calls), trace=tuple(trace), total_cost=total_cost,
            elapsed_ms=elapsed(), reason=reason,
        )
