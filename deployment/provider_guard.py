"""Provider-neutral execution guard for live model adapters.

The adapter contract receives the remaining USD budget and timeout on every
invocation. A concrete SDK adapter MUST enforce both at the provider/request
layer; this wrapper validates the returned usage and prevents subsequent calls
after a limit is reached. It never creates clients or performs network I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
import math
from decimal import Decimal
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


class RequestNotSentError(RuntimeError):
    """The adapter refused before any network request was sent. The call costs nothing."""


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
        self._max_cost = Decimal(str(max_cost_usd))
        self._max_calls = max_calls
        self._timeout = timeout_seconds
        self._calls = 0
        self._spent = Decimal('0')
        self._last_duration: float | None = None
        self._cost_unknown = False
        self._lock = threading.Lock()
        self._invoke_lock = threading.Lock()

    @property
    def usage(self) -> ProviderUsage:
        with self._lock:
            return ProviderUsage(self._calls, float(self._spent), self._last_duration)

    def generate(self, task: str) -> ModelResponse:
        # Serialize budget reservation and invocation so concurrent requests
        # cannot each spend the same remaining balance.
        with self._invoke_lock:
            return self._generate_serial(task)

    def _generate_serial(self, task: str) -> ModelResponse:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must not be empty")
        with self._lock:
            if self._cost_unknown:
                raise ProviderGuardError("previous provider call has unknown cost; refusing further calls")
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
                task, timeout_seconds=self._timeout, max_cost_usd=float(remaining)
            )
        except RequestNotSentError:
            # Nothing reached the network, so nothing was billed. The call slot stays
            # reserved (conservative), but later calls remain allowed.
            with self._lock:
                self._last_duration = (time.monotonic() - started) * 1000
            raise
        except Exception:
            # The request may have been billed before a transport failure.
            with self._lock:
                self._cost_unknown = True
                self._last_duration = (time.monotonic() - started) * 1000
            raise
        elapsed = time.monotonic() - started

        if not isinstance(response, ModelResponse):
            with self._lock:
                self._cost_unknown = True
                self._last_duration = elapsed * 1000
            raise ProviderGuardError("provider adapter must return ModelResponse")
        if response.cost is None or response.cost_source == "unknown":
            with self._lock:
                self._cost_unknown = True
                self._last_duration = max(response.duration_ms, elapsed * 1000)
            raise ProviderGuardError("provider response must report a known cost")
        if not math.isfinite(response.cost) or response.cost < 0:
            with self._lock:
                self._cost_unknown = True
                self._last_duration = max(response.duration_ms, elapsed * 1000)
            raise ProviderGuardError("provider response reported an invalid cost")

        # Record known billed usage even when the provider returned late or
        # exceeded its requested ceiling; never hide an observed overrun.
        with self._lock:
            self._spent += Decimal(str(response.cost))
            self._last_duration = max(response.duration_ms, elapsed * 1000)
            over_budget = self._spent > self._max_cost

        if elapsed > self._timeout:
            raise ProviderGuardError(
                "provider adapter returned after timeout; adapter must enforce "
                "the request timeout at the transport/SDK layer"
            )
        if Decimal(str(response.cost)) > remaining or over_budget:
            raise ProviderGuardError("provider response exceeded remaining cost budget")
        return response
