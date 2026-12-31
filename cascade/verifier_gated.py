"""Verifier-gated specialist-first cascade policy."""
from __future__ import annotations

from enum import Enum

from .contracts import Abort, Accept, Call, DecisionContext
from .guard import invoke_guarded


class VerifierOutcome(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    INCONCLUSIVE = "inconclusive"


class VerifierGatedSpecialistStrategy:
    """Use a specialist first; escalate only when independent verification fails.

    The full harness tier is eligible only when the caller explicitly supplies
    evidence that the configured tier has demonstrated tool-use capability.

    The verifier runs under the same time limits as a model call: the tighter
    of ``call_timeout_ms`` and the time left in ``max_elapsed_ms``. A verifier
    that runs out of time counts as ``inconclusive`` and its late result is
    discarded, so an answer is never accepted after the run budget expired.
    """

    def __init__(
        self,
        verifier,
        *,
        harness_tool_use_capable: bool,
        tool_use_evidence: str,
    ) -> None:
        if not callable(verifier):
            raise TypeError("verifier must be callable")
        if not harness_tool_use_capable:
            raise ValueError("harness tier is ineligible without demonstrated tool-use capability")
        if not isinstance(tool_use_evidence, str) or not tool_use_evidence.strip():
            raise ValueError("tool_use_evidence must identify the capability evidence")
        self._verifier = verifier
        self.tool_use_evidence = tool_use_evidence

    def decide(self, context: DecisionContext):
        if not context.history:
            return Call(context.request.weak_model_id, "specialist first attempt")

        latest = context.history[-1]
        timed_out, raw_outcome = self._verify(context, latest.output)
        if timed_out:
            outcome = VerifierOutcome.INCONCLUSIVE
        else:
            try:
                outcome = VerifierOutcome(raw_outcome)
            except (TypeError, ValueError):
                return Abort("independent verifier returned an invalid outcome")
        detail = f"{outcome.value} ({raw_outcome})" if timed_out else outcome.value

        if latest.model_id == context.request.weak_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept("independent verifier accepted specialist output")
            if outcome in (VerifierOutcome.REJECT, VerifierOutcome.INCONCLUSIVE):
                return Call(
                    context.request.strong_model_id,
                    f"specialist verifier outcome: {detail}; escalate to tool-capable harness",
                )

        if latest.model_id == context.request.strong_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept("independent verifier accepted harness output")
            return Abort(f"harness output not accepted by verifier: {detail}")

        return Abort("latest model is outside the configured specialist/harness pair")

    def _verify(self, context: DecisionContext, output: str) -> tuple[bool, object]:
        """Run the verifier within the run's time limits.

        Returns ``(True, reason)`` when the verifier could not finish in time,
        otherwise ``(False, raw_outcome)``. A verifier exception propagates, so
        the engine ends the run as ``failed`` with the original error.
        """
        request = context.request
        limits: list[tuple[float, str]] = []
        if request.call_timeout_ms is not None:
            limits.append((request.call_timeout_ms, "the per-call timeout"))
        if request.max_elapsed_ms is not None:
            limits.append((request.max_elapsed_ms - context.elapsed_ms, "the run elapsed-time budget"))
        if not limits:
            return False, self._verifier(request.task, output)

        timeout_ms, scope = min(limits, key=lambda item: item[0])
        if timeout_ms <= 0:
            return True, f"no time left in {scope} to verify"
        guarded = invoke_guarded(
            lambda: self._verifier(request.task, output), timeout_ms=timeout_ms, token=None
        )
        if guarded.kind == "timeout":
            return True, f"verifier exceeded {scope}"
        if guarded.kind == "error" and guarded.error is not None:
            raise guarded.error
        return False, guarded.value
