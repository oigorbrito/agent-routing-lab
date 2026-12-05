"""Verifier-gated specialist-first cascade policy."""
from __future__ import annotations

from enum import Enum

from .contracts import Abort, Accept, Call, DecisionContext


class VerifierOutcome(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    INCONCLUSIVE = "inconclusive"


class VerifierGatedSpecialistStrategy:
    """Use a specialist first; escalate only when independent verification fails.

    The full harness tier is eligible only when the caller explicitly supplies
    evidence that the configured tier has demonstrated tool-use capability.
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
        raw_outcome = self._verifier(context.request.task, latest.output)
        try:
            outcome = VerifierOutcome(raw_outcome)
        except (TypeError, ValueError):
            return Abort("independent verifier returned an invalid outcome")

        if latest.model_id == context.request.weak_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept("independent verifier accepted specialist output")
            if outcome in (VerifierOutcome.REJECT, VerifierOutcome.INCONCLUSIVE):
                return Call(
                    context.request.strong_model_id,
                    f"specialist verifier outcome: {outcome.value}; escalate to tool-capable harness",
                )

        if latest.model_id == context.request.strong_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept("independent verifier accepted harness output")
            return Abort(f"harness output not accepted by verifier: {outcome.value}")

        return Abort("latest model is outside the configured specialist/harness pair")
