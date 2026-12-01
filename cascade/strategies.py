"""Built-in cascade policies."""
from __future__ import annotations

from collections.abc import Callable

from .contracts import Accept, Abort, Call, DecisionContext


class WeakFirstStrategy:
    """Try the weak tier first; escalate once if the verifier rejects it."""

    def __init__(self, verifier: Callable[[str, str], bool]) -> None:
        self._verifier = verifier

    def decide(self, context: DecisionContext):
        if not context.history:
            return Call(context.request.weak_model_id, "start with the economical model")
        latest = context.history[-1]
        if self._verifier(context.request.task, latest.output):
            return Accept("verifier accepted the latest answer")
        if latest.model_id == context.request.weak_model_id:
            return Call(context.request.strong_model_id, "weak answer rejected; escalate")
        return Abort("strong answer rejected; no further tier is configured")
