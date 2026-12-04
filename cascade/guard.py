"""Bounded execution of a single model call: timeout and cancellation.

A Python thread cannot be forcibly stopped. The guard therefore never blocks
past its deadline and never trusts a late result: when a call times out or is
cancelled, the worker is marked abandoned, its eventual return value or
exception is discarded, and the caller stops waiting immediately. The
provider-side request may still complete in the background; callers must treat
its cost as unknown.

Abandonment is also visible to the call itself. ``call_abandoned()`` lets a
model adapter that retries stop before its next attempt, so that no request is
sent after the caller has given up. Worker threads are daemonic, so an
abandoned call cannot keep the interpreter alive.
"""
from __future__ import annotations

import contextvars
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Literal

Kind = Literal["ok", "error", "timeout", "cancelled"]

_POLL_SECONDS = 0.01
_CALL_ABANDON: contextvars.ContextVar["CancellationToken | None"] = contextvars.ContextVar(
    "cascade_call_abandon", default=None
)


class CancellationToken:
    """Cooperative cancellation flag shared by a caller and one or more runs."""

    def __init__(self) -> None:
        self._event = threading.Event()

    def cancel(self) -> None:
        self._event.set()

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def wait(self, timeout: float) -> bool:
        """Block up to ``timeout`` seconds; return True if the token is cancelled."""
        return self._event.wait(timeout)


class ModelCallTimeout(TimeoutError):
    """A model call exceeded its effective timeout; its result is discarded."""


class ModelCallCancelled(RuntimeError):
    """A model call was abandoned because the caller cancelled the run."""


def call_abandoned() -> bool:
    """True when the current model call has been abandoned by its guard.

    Always False outside a guarded call. Adapters that retry must check it
    before every attempt and while waiting between attempts.
    """
    token = _CALL_ABANDON.get()
    return token is not None and token.cancelled


def abandonment_token() -> CancellationToken | None:
    """The per-call abandonment token, or None outside a guarded call."""
    return _CALL_ABANDON.get()


@dataclass(frozen=True)
class GuardOutcome:
    kind: Kind
    value: Any = None
    error: BaseException | None = None
    started: bool = True


class _Slot:
    def __init__(self, abandon: CancellationToken) -> None:
        self.lock = threading.Lock()
        self.done = threading.Event()
        self.outcome: GuardOutcome | None = None
        self.abandoned = False
        self.abandon = abandon


def invoke_guarded(
    call: Callable[[], Any],
    *,
    timeout_ms: float | None,
    token: CancellationToken | None,
) -> GuardOutcome:
    """Run ``call`` with an optional deadline and cancellation.

    ``timeout_ms`` of None means no time limit from this guard. Returns exactly
    one outcome: ``ok`` or ``error`` if the call finished in time, ``timeout``
    if the deadline passed first, ``cancelled`` if the token was set first. A
    call that already finished is never reported as timed out.
    """
    if timeout_ms is not None and (timeout_ms != timeout_ms or timeout_ms <= 0):
        raise ValueError("timeout_ms must be a positive number or None")
    if token is not None and token.cancelled:
        return GuardOutcome("cancelled", started=False)

    slot = _Slot(CancellationToken())

    def run_with_abandon_signal() -> Any:
        _CALL_ABANDON.set(slot.abandon)
        return call()

    def worker() -> None:
        try:
            context = contextvars.copy_context()
            outcome = GuardOutcome("ok", value=context.run(run_with_abandon_signal))
        except BaseException as exc:  # noqa: BLE001 - every failure is reported uniformly
            outcome = GuardOutcome("error", error=exc)
        with slot.lock:
            if not slot.abandoned:
                slot.outcome = outcome
        slot.done.set()

    thread = threading.Thread(target=worker, name="cascade-model-call", daemon=True)
    thread.start()
    deadline = None if timeout_ms is None else time.monotonic() + timeout_ms / 1000.0

    while True:
        if slot.done.wait(_POLL_SECONDS):
            with slot.lock:
                return slot.outcome or GuardOutcome("error", error=RuntimeError("worker produced no outcome"))
        if token is not None and token.cancelled:
            return _abandon(slot, GuardOutcome("cancelled"))
        if deadline is not None and time.monotonic() >= deadline:
            return _abandon(slot, GuardOutcome("timeout"))


def _abandon(slot: _Slot, fallback: GuardOutcome) -> GuardOutcome:
    """Mark the slot abandoned unless the worker finished in the meantime."""
    with slot.lock:
        if slot.outcome is not None:
            return slot.outcome
        slot.abandoned = True
        slot.abandon.cancel()
        return fallback
