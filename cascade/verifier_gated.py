"""Verifier-gated escalation: try the first tier, escalate when verification fails.

``VerifierGatedSpecialistStrategy`` is the tri-state, specialist-first policy
of issue #38. ``WeakFirstStrategy`` (in ``cascade.strategies``) is the same flow
with a yes/no verifier. Both share ``VerifiedEscalationStrategy``, so the
decision rules, the verifier time limit and the trace wording live in one place.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum

from .contracts import Abort, Accept, Action, Call, DecisionContext
from .guard import invoke_guarded


class VerifierOutcome(str, Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    INCONCLUSIVE = "inconclusive"


@dataclass(frozen=True)
class VerifierVerdict:
    """A verifier outcome with optional feedback, such as a failing test's output.

    A verifier may return a bare ``VerifierOutcome`` (or its string value)
    instead; the feedback is then empty.
    """

    outcome: VerifierOutcome | str
    feedback: str = ""


EscalationPrompt = Callable[[str, str, VerifierOutcome, str], str]


def repair_prompt(task: str, rejected_answer: str, outcome: VerifierOutcome, feedback: str) -> str:
    """Default escalation prompt: the task, the rejected answer and the verifier's result.

    This follows the cascade of arXiv 2612.04403, where the harness receives
    the rejected candidate and the verification result and repairs it instead
    of starting over.
    """
    return (
        f"{task}\n\n"
        "A previous attempt at this task was not accepted by an independent verifier.\n"
        f"Verifier outcome: {outcome.value}\n"
        f"Verifier feedback: {feedback.strip() or 'none provided'}\n\n"
        "Previous attempt:\n"
        f"{rejected_answer}\n\n"
        "Repair the previous attempt so that it solves the task, "
        "or replace it if it cannot be repaired."
    )


class VerifiedEscalationStrategy:
    """Call the first tier, verify, escalate once, verify again.

    - First decision: call ``weak_model_id``.
    - First-tier answer: ``accept`` returns it; ``reject`` or ``inconclusive``
      calls ``strong_model_id``.
    - Second-tier answer: ``accept`` returns it; anything else aborts.
    - An invalid verifier outcome aborts; a verifier exception ends the run as
      ``failed`` with the original error.

    The verifier runs under the same time limits as a model call: the tighter
    of ``call_timeout_ms`` and the time left in ``max_elapsed_ms``. A verifier
    that runs out of time counts as ``inconclusive`` and its late result is
    discarded, so an answer is never accepted after the run budget expired.

    With ``escalation_prompt`` set, the second tier receives that prompt (by
    default ``repair_prompt``) instead of the bare task. The verifier always
    judges answers against the original task.
    """

    distinct_tiers_reason = "first and second tier must be different models"
    first_call_reason = "first-tier attempt"
    first_accept_reason = "verifier accepted first-tier output"
    second_accept_reason = "verifier accepted second-tier output"

    def __init__(
        self,
        verifier: Callable[[str, str], object],
        *,
        escalation_prompt: EscalationPrompt | None = None,
        require_distinct_tiers: bool = True,
    ) -> None:
        if not callable(verifier):
            raise TypeError("verifier must be callable")
        if escalation_prompt is not None and not callable(escalation_prompt):
            raise TypeError("escalation_prompt must be callable or None")
        self._verifier = verifier
        self._escalation_prompt = escalation_prompt
        self._require_distinct_tiers = require_distinct_tiers

    # Subclasses map their verifier's raw value to a verdict and word the trace.
    def _to_verdict(self, raw: object) -> VerifierVerdict | None:
        outcome: object = raw
        feedback: object = ""
        if isinstance(raw, VerifierVerdict):
            outcome, feedback = raw.outcome, raw.feedback
        try:
            return VerifierVerdict(VerifierOutcome(outcome), "" if feedback is None else str(feedback))
        except (TypeError, ValueError):
            return None

    def _escalate_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        return f"first-tier verifier outcome: {detail}; escalate"

    def _second_reject_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        return f"second-tier output not accepted by verifier: {detail}"

    def decide(self, context: DecisionContext) -> Action:
        request = context.request
        if not context.history:
            if self._require_distinct_tiers and request.weak_model_id == request.strong_model_id:
                return Abort(self.distinct_tiers_reason)
            return Call(request.weak_model_id, self.first_call_reason)

        latest = context.history[-1]
        timed_out, raw = self._verify(context, latest.output)
        if timed_out:
            verdict = VerifierVerdict(VerifierOutcome.INCONCLUSIVE, str(raw))
            detail = f"{VerifierOutcome.INCONCLUSIVE.value} ({raw})"
        else:
            parsed = self._to_verdict(raw)
            if parsed is None:
                return Abort("independent verifier returned an invalid outcome")
            verdict = parsed
            detail = VerifierOutcome(verdict.outcome).value
        outcome = VerifierOutcome(verdict.outcome)

        if latest.model_id == request.weak_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept(self.first_accept_reason)
            prompt = None
            if self._escalation_prompt is not None:
                prompt = self._escalation_prompt(request.task, latest.output, outcome, verdict.feedback)
            reason = self._escalate_reason(outcome, detail)
            if prompt is not None:
                reason += " (with the escalation prompt)"
            return Call(request.strong_model_id, reason, task=prompt)

        if latest.model_id == request.strong_model_id:
            if outcome is VerifierOutcome.ACCEPT:
                return Accept(self.second_accept_reason)
            return Abort(self._second_reject_reason(outcome, detail))

        return Abort("latest model is outside the configured tier pair")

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


class VerifierGatedSpecialistStrategy(VerifiedEscalationStrategy):
    """Use a specialist first; escalate only when independent verification fails.

    The full harness tier is eligible only when the caller explicitly supplies
    evidence that the configured tier has demonstrated tool-use capability.
    Specialist and harness must be different models. By default the harness
    receives the rejected answer and the verifier's feedback (``repair_prompt``);
    pass ``escalation_prompt=None`` to send it the bare task instead.
    """

    distinct_tiers_reason = "specialist and harness must be different models"
    first_call_reason = "specialist first attempt"
    first_accept_reason = "independent verifier accepted specialist output"
    second_accept_reason = "independent verifier accepted harness output"

    def __init__(
        self,
        verifier: Callable[[str, str], object],
        *,
        harness_tool_use_capable: bool,
        tool_use_evidence: str,
        escalation_prompt: EscalationPrompt | None = repair_prompt,
    ) -> None:
        if not harness_tool_use_capable:
            raise ValueError("harness tier is ineligible without demonstrated tool-use capability")
        if not isinstance(tool_use_evidence, str) or not tool_use_evidence.strip():
            raise ValueError("tool_use_evidence must identify the capability evidence")
        super().__init__(verifier, escalation_prompt=escalation_prompt, require_distinct_tiers=True)
        self.tool_use_evidence = tool_use_evidence

    def _escalate_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        return f"specialist verifier outcome: {detail}; escalate to tool-capable harness"

    def _second_reject_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        return f"harness output not accepted by verifier: {detail}"
