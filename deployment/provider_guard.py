"""Provider-neutral execution guard for live model adapters.

The adapter contract receives the remaining USD budget and timeout on every
invocation. A concrete SDK adapter MUST enforce both at the provider/request
layer; this wrapper validates the returned usage and prevents subsequent calls
after a limit is reached. It never creates clients or performs network I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
import threading
import time
from typing import Callable, Protocol

from cascade.contracts import ModelResponse


class ProviderCall(Protocol):
    """Provider adapter contract; implementations must enforce both kwargs."""

    def __call__(
        self, task: str, *, timeout_seconds: float, max_cost_usd: float
    ) -> ModelResponse: ...


class ProviderGuardError(RuntimeError):
    """A provider invocation violated a configured execution guard."""


@dataclass(frozen=True)
class ProviderUsage:
    calls: int
    spent_cost_usd: float
    last_duration_ms: float | None


class GuardedProvider:
    """Wrap a provider callable with cumulative call/cost/timeout checks.

    This class is deliberately provider-neutral. The callback is responsible
    for enforcing timeout_seconds and max_cost_usd during the remote request;
    the guard also checks elapsed time and reported cost after it returns.
    """

    def __init__(
        self,
        call: ProviderCall,
        *,
        max_cost_usd: float,
        max_calls: int,
        timeout_seconds: float,
    ) -> None:
        if not callable(call):
            raise TypeError("call must be callable")
        if not math.isfinite(max_cost_usd) or max_cost_usd <= 0:
            raise ValueError("max_cost_usd must be finite and positive")
        if isinstance(max_calls, bool) or not isinstance(max_calls, int) or max_calls < 1:
            raise ValueError("max_calls must be a positive integer")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        self._call = call
        self._max_cost = max_cost_usd
        self._max_calls = max_calls
        self._timeout = timeout_seconds
        self._calls = 0
        self._spent = 0.0
        self._last_duration: float | None = None
        self._lock = threading.Lock()
        self._invoke_lock = threading.Lock()

    @property
    def usage(self) -> ProviderUsage:
        with self._lock:
            return ProviderUsage(self._calls, self._spent, self._last_duration)

    def generate(self, task: str) -> ModelResponse:
        # Serialize budget reservation and invocation so concurrent requests
        # cannot each spend the same remaining balance.
        with self._invoke_lock:
            return self._generate_serial(task)

    def _generate_serial(self, task: str) -> ModelResponse:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must not be empty")
        with self._lock:
            if self._calls >= self._max_calls:
                raise ProviderGuardError("maximum provider call count reached")
            remaining = self._max_cost - self._spent
            if remaining <= 0:
                raise ProviderGuardError("provider cost budget exhausted")
            # Reserve the call slot before releasing the lock: concurrent callers
            # cannot exceed the configured maximum call count.
            self._calls += 1

        started = time.monotonic()
        try:
            response = self._call(
                task, timeout_seconds=self._timeout, max_cost_usd=remaining
            )
        except Exception:
            raise
        elapsed = time.monotonic() - started
        self._last_duration = elapsed * 1000

        if elapsed > self._timeout:
            raise ProviderGuardError(
                "provider adapter returned after timeout; adapter must enforce "
                "the request timeout at the transport/SDK layer"
            )
        if not isinstance(response, ModelResponse):
            raise ProviderGuardError("provider adapter must return ModelResponse")
        if response.cost is None or response.cost_source == "unknown":
            raise ProviderGuardError("provider response must report a known cost")
        if not math.isfinite(response.cost) or response.cost < 0:
            raise ProviderGuardError("provider response reported an invalid cost")
        if response.cost > remaining:
            raise ProviderGuardError("provider response exceeded remaining cost budget")

        with self._lock:
            self._spent += response.cost
            self._last_duration = max(response.duration_ms, elapsed * 1000)
            if self._spent > self._max_cost:
                raise ProviderGuardError("cumulative provider cost budget exceeded")
        return response
