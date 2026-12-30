"""Execution adapter for FrugalGPT's native LLMCascade.get_completion.

The upstream cascade owns model ordering, score thresholds, stopping, and cost
accumulation. This adapter only injects provider calls and normalizes the result.
It intentionally accepts an already initialized native LLMCascade instance:
loading FrugalGPT's scorer artifacts and its legacy provider stack is an
explicit deployment/bootstrap concern, not something silently emulated here.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable, Mapping
from typing import Any

from adapter_lab.contract import AdapterManifest, EvaluationRequest, EvaluationResult

from cascade.guard import CancellationToken, ModelCallCancelled, ModelCallTimeout, invoke_guarded

from .llmchain import FRUGALGPT_COMMIT


Provider = Callable[[str, Any], tuple[str, float]]


class _ProviderBridge:
    """Implements the small MyLLMEngine surface used by LLMCascade."""

    def __init__(self, providers: Mapping[str, Provider]) -> None:
        if not providers:
            raise ValueError("at least one FrugalGPT provider must be supplied")
        self._providers = dict(providers)
        self._cost = 0.0
        self._calls: list[dict[str, Any]] = []
        self._timeout_ms: float | None = None
        self._cancel: CancellationToken | None = None

    def reset(self, *, timeout_ms: float | None = None, cancel: CancellationToken | None = None) -> None:
        self._cost = 0.0
        self._calls.clear()
        self._timeout_ms = timeout_ms
        self._cancel = cancel

    @property
    def trace(self) -> tuple[dict[str, Any], ...]:
        return tuple(dict(item) for item in self._calls)

    def get_completion(self, query: str, service_name: str, genparams: Any) -> str:
        try:
            provider = self._providers[service_name]
        except KeyError as exc:
            raise ValueError(f"no provider registered for FrugalGPT service {service_name!r}") from exc
        started = time.monotonic()
        outcome = invoke_guarded(
            lambda: provider(query, genparams), timeout_ms=self._timeout_ms, token=self._cancel
        )
        duration_ms = (time.monotonic() - started) * 1000
        if outcome.kind == "cancelled":
            self._calls.append({
                "sequence": len(self._calls) + 1, "event": "model_call_cancelled",
                "model_id": service_name, "duration_ms": duration_ms,
                "cost": None, "cost_source": "unknown-cancelled",
            })
            raise ModelCallCancelled(f"run cancelled before or during FrugalGPT call to {service_name!r}")
        if outcome.kind == "timeout":
            self._calls.append({
                "sequence": len(self._calls) + 1, "event": "model_call_timeout",
                "model_id": service_name, "duration_ms": duration_ms,
                "cost": None, "cost_source": "unknown-timed-out",
            })
            raise ModelCallTimeout(f"FrugalGPT call to {service_name!r} exceeded its timeout")
        if outcome.kind == "error":
            if outcome.error is None:  # guard contract: "error" always carries the exception
                raise RuntimeError(f"FrugalGPT call to {service_name!r} failed without an exception")
            raise outcome.error
        result = outcome.value
        if not isinstance(result, tuple) or len(result) != 2:
            raise TypeError(
                f"provider {service_name!r} must return (text, actual_cost)"
            )
        text, cost = result
        if not isinstance(text, str):
            raise TypeError(f"provider {service_name!r} response text must be a string")
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or not math.isfinite(float(cost)) or cost < 0:
            raise ValueError(f"provider {service_name!r} must report a non-negative actual cost")
        self._cost = float(cost)
        self._calls.append({
            "sequence": len(self._calls) + 1,
            "event": "model_call",
            "model_id": service_name,
            "duration_ms": duration_ms,
            "cost": self._cost,
            "cost_source": "provider-reported",
        })
        return text

    def get_cost(self) -> float:
        return self._cost


class FrugalGPTLLMCascadeAdapter:
    """Run the original FrugalGPT LLMCascade decision and generation loop.

    Pass an initialized upstream LLMCascade instance whose LLMChain and
    MyScores have been loaded from genuine FrugalGPT strategy/scorer artifacts.
    Provider callables are keyed by the exact service names in that strategy
    and return (generated_text, actual_cost) for every call.
    """

    def __init__(
        self,
        native_cascade: Any,
        providers: Mapping[str, Provider],
        genparams: Any,
    ) -> None:
        required = ("get_completion", "LLMChain", "MyScores")
        missing = [name for name in required if not hasattr(native_cascade, name)]
        if missing:
            raise TypeError(f"native FrugalGPT LLMCascade is missing: {', '.join(missing)}")
        if genparams is None:
            raise ValueError("genparams must be a native FrugalGPT GenerationParameter")
        self._native = native_cascade
        # LLMCascade.train() initializes this field (default: empty prefix),
        # but LLMCascade.load() does not. Supply the native train() default so
        # an artifact-loaded cascade can execute without running training.
        if not hasattr(self._native, "prefix"):
            self._native.prefix = ""
        self._bridge = _ProviderBridge(providers)
        self._last_trace: tuple[dict[str, Any], ...] = ()
        self._native.MyLLMEngine = self._bridge
        self._genparams = genparams
        self._manifest = AdapterManifest(
            adapter_id="frugalgpt.llmcascade.get_completion",
            project="stanford-futuredata/FrugalGPT",
            module="src/FrugalGPT/llmcascade.py:LLMCascade.get_completion",
            version=FRUGALGPT_COMMIT,
            capabilities=("native-cascade-execution", "native-score-gates", "provider-injection"),
        )

    @property
    def manifest(self) -> AdapterManifest:
        return self._manifest

    @property
    def trace(self) -> tuple[dict[str, Any], ...]:
        """Observed provider-call trace; native score/decision events are not exposed."""
        return self._last_trace

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        query = request.input.get("query")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("input.query must be a non-empty string")
        started = time.monotonic()
        timeout_ms = request.options.get("call_timeout_ms")
        cancel = request.options.get("cancel_token")
        if timeout_ms is not None and (isinstance(timeout_ms, bool) or not isinstance(timeout_ms, (int, float)) or timeout_ms <= 0):
            raise ValueError("options.call_timeout_ms must be a positive number")
        if cancel is not None and not isinstance(cancel, CancellationToken):
            raise TypeError("options.cancel_token must be a cascade.guard.CancellationToken")
        self._bridge.reset(timeout_ms=timeout_ms, cancel=cancel)
        # This is the upstream method itself: it advances LLMChain, invokes
        # MyScores, and stops on FrugalGPT's native score threshold.
        try:
            answer = self._native.get_completion(query=query, genparams=self._genparams)
        finally:
            self._last_trace = self._bridge.trace
        duration_ms = (time.monotonic() - started) * 1000
        cost = self._native.get_cost() if hasattr(self._native, "get_cost") else None
        return EvaluationResult(
            output={"answer": answer, "cost": cost},
            adapter_id=self.manifest.adapter_id,
            duration_ms=duration_ms,
            usage={"cost": cost} if cost is not None else {},
            metadata={
                "upstream_commit": FRUGALGPT_COMMIT,
                "upstream_operation": "LLMCascade.get_completion",
                "decision_owner": "FrugalGPT native LLMChain and Score objects",
                "provider_injection": "provider callables supplied by harness",
                "artifact_requirement": "native cascade strategy and trained scorer objects",
                "provider_call_trace": self._last_trace,
                "trace_scope": "native_model_calls_only; score/decision events remain upstream-owned",
            },
        )

    def close(self) -> None:
        return None
