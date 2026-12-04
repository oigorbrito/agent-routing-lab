"""Provider-neutral execution guard for live model adapters.

The adapter contract receives the remaining USD budget and timeout on every
invocation. A concrete SDK adapter MUST enforce both at the provider/request
layer; this wrapper validates the returned usage and prevents subsequent calls
after a limit is reached. It never creates clients or performs network I/O.

A BudgetLedger can be shared by several guards (for example, one per model in a
run). The ledger then enforces one aggregate call count and cost ceiling across
all of them, while each guard still forwards the remaining aggregate budget.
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


class BudgetLedger:
    """Cumulative call and cost ceiling that one or more guards may share.

    A call slot is reserved before the remote request and is never released, even
    when the request is refused before sending. Reservation is atomic across all
    guards that share the ledger, so concurrent guards cannot both spend the same
    remaining balance.
    """

    def __init__(self, *, max_cost_usd: float, max_calls: int) -> None:
        if not math.isfinite(max_cost_usd) or max_cost_usd <= 0:
            raise ValueError("max_cost_usd must be finite and positive")
        if isinstance(max_calls, bool) or not isinstance(max_calls, int) or max_calls < 1:
            raise ValueError("max_calls must be a positive integer")
        self._max_cost = Decimal(str(max_cost_usd))
        self._max_calls = max_calls
        self._calls = 0
        self._spent = Decimal("0")
        self._cost_unknown = False
        self._lock = threading.Lock()

    @property
    def max_cost_usd(self) -> float:
        return float(self._max_cost)

    @property
    def max_calls(self) -> int:
        return self._max_calls

    def reserve(self) -> Decimal:
        """Reserve one call slot and return the remaining aggregate cost budget."""
        with self._lock:
            if self._cost_unknown:
                raise ProviderGuardError("previous provider call has unknown cost; refusing further calls")
            if self._calls >= self._max_calls:
                raise ProviderGuardError("maximum provider call count reached")
            remaining = self._max_cost - self._spent
            if remaining <= 0:
                raise ProviderGuardError("provider cost budget exhausted")
            self._calls += 1
            return remaining

    def settle(self, cost: Decimal) -> bool:
        """Record billed cost. Return True when the aggregate ceiling is now exceeded."""
        with self._lock:
            self._spent += cost
            return self._spent > self._max_cost

    def mark_unknown(self) -> None:
        with self._lock:
            self._cost_unknown = True

    def snapshot(self) -> tuple[int, float, bool]:
        with self._lock:
            return self._calls, float(self._spent), self._cost_unknown


class GuardedProvider:
    """Wrap a provider callable with cumulative call/cost/timeout checks.

    This class is deliberately provider-neutral. The callback is responsible
    for enforcing timeout_seconds and max_cost_usd during the remote request;
    the guard also checks elapsed time and reported cost after it returns.

    Pass ``ledger`` to share one aggregate ceiling with other guards. Without it,
    ``max_cost_usd`` and ``max_calls`` form a private ledger for this guard.
    """

    def __init__(
        self,
        call: ProviderCall,
        *,
        timeout_seconds: float,
        max_cost_usd: float | None = None,
        max_calls: int | None = None,
        ledger: BudgetLedger | None = None,
    ) -> None:
        if not callable(call):
            raise TypeError("call must be callable")
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be finite and positive")
        if ledger is None:
            if max_cost_usd is None or max_calls is None:
                raise TypeError("max_cost_usd and max_calls are required without a shared ledger")
            ledger = BudgetLedger(max_cost_usd=max_cost_usd, max_calls=max_calls)
        self._call = call
        self._timeout = timeout_seconds
        self._ledger = ledger
        self._last_duration: float | None = None
        self._lock = threading.Lock()
        self._invoke_lock = threading.Lock()

    @property
    def ledger(self) -> BudgetLedger:
        return self._ledger

    @property
    def usage(self) -> ProviderUsage:
        """Usage recorded in the ledger. Aggregate when the ledger is shared."""
        calls, spent, _unknown = self._ledger.snapshot()
        with self._lock:
            return ProviderUsage(calls, spent, self._last_duration)

    def generate(self, task: str) -> ModelResponse:
        # Serialize budget reservation and invocation so this guard cannot overlap
        # its own requests. Reservation itself is atomic across shared guards.
        with self._invoke_lock:
            return self._generate_serial(task)

    def _generate_serial(self, task: str) -> ModelResponse:
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must not be empty")
        remaining = self._ledger.reserve()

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
            self._ledger.mark_unknown()
            with self._lock:
                self._last_duration = (time.monotonic() - started) * 1000
            raise
        elapsed = time.monotonic() - started

        if not isinstance(response, ModelResponse):
            self._ledger.mark_unknown()
            with self._lock:
                self._last_duration = elapsed * 1000
            raise ProviderGuardError("provider adapter must return ModelResponse")
        if response.cost is None or response.cost_source == "unknown":
            self._ledger.mark_unknown()
            with self._lock:
                self._last_duration = max(response.duration_ms, elapsed * 1000)
            raise ProviderGuardError("provider response must report a known cost")
        if not math.isfinite(response.cost) or response.cost < 0:
            self._ledger.mark_unknown()
            with self._lock:
                self._last_duration = max(response.duration_ms, elapsed * 1000)
            raise ProviderGuardError("provider response reported an invalid cost")

        # Record known billed usage even when the provider returned late or
        # exceeded its requested ceiling; never hide an observed overrun.
        cost = Decimal(str(response.cost))
        over_budget = self._ledger.settle(cost)
        with self._lock:
            self._last_duration = max(response.duration_ms, elapsed * 1000)

        if elapsed > self._timeout:
            raise ProviderGuardError(
                "provider adapter returned after timeout; adapter must enforce "
                "the request timeout at the transport/SDK layer"
            )
        if cost > remaining or over_budget:
            raise ProviderGuardError("provider response exceeded remaining cost budget")
        return response
