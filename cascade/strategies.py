"""Built-in cascade policies."""
from __future__ import annotations

from collections.abc import Callable
import json
from pathlib import Path

from .contracts import Accept, Abort, Call, DecisionContext
from .verifier_gated import VerifiedEscalationStrategy, VerifierOutcome, VerifierVerdict


class WeakFirstStrategy(VerifiedEscalationStrategy):
    """Try the weak tier first; escalate once if the verifier rejects it.

    The yes/no form of ``VerifierGatedSpecialistStrategy``: a truthy verifier
    result accepts, anything else rejects. It shares the decision rules and
    the verifier time limit, sends the strong tier the bare task, and allows
    the same model id on both tiers, as before.
    """

    first_call_reason = "start with the economical model"
    first_accept_reason = "verifier accepted the latest answer"
    second_accept_reason = "verifier accepted the latest answer"

    def __init__(self, verifier: Callable[[str, str], bool]) -> None:
        super().__init__(verifier, escalation_prompt=None, require_distinct_tiers=False)

    def _to_verdict(self, raw: object) -> VerifierVerdict | None:
        return VerifierVerdict(VerifierOutcome.ACCEPT if raw else VerifierOutcome.REJECT)

    def _escalate_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        if outcome is VerifierOutcome.REJECT:
            return "weak answer rejected; escalate"
        return f"weak answer not verified ({detail}); escalate"

    def _second_reject_reason(self, outcome: VerifierOutcome, detail: str) -> str:
        if outcome is VerifierOutcome.REJECT:
            return "strong answer rejected; no further tier is configured"
        return f"strong answer not verified ({detail}); no further tier is configured"

class LLMRoutingEngineStrategy:
    """Compose the pinned LRE router/verifier gates inside the generic engine.

    The strategy delegates every routing and answer-quality decision to the
    upstream adapter. Embedding production remains an injected concern so the
    caller can use the exact embedding model/artifact expected by LRE.
    """

    def __init__(
        self,
        adapter,
        *,
        query_embedding,
        answer_embedder: Callable[[str], object],
        router_artifact_dir: str,
        verifier_artifact_dir: str,
        weak_model: str,
        strong_model: str,
        alpha: float | None = None,
        tau: float | None = None,
    ) -> None:
        if not router_artifact_dir or not verifier_artifact_dir:
            raise ValueError("router and verifier artifact directories are required")
        if not weak_model or not strong_model or weak_model == strong_model:
            raise ValueError("distinct weak_model and strong_model ids are required")
        if not callable(answer_embedder):
            raise TypeError("answer_embedder must be callable")
        self._adapter = adapter
        self._query_embedding = tuple(query_embedding)
        if not self._query_embedding:
            raise ValueError("query_embedding must not be empty")
        self._answer_embedder = answer_embedder
        self._options: dict[str, object] = {
            "router_artifact_dir": router_artifact_dir,
            "verifier_artifact_dir": verifier_artifact_dir,
            "weak_model": weak_model,
            "strong_model": strong_model,
        }
        if alpha is None:
            # The native LRE adapter uses a different default alpha for
            # route-only and joint cascade operations. Pin the joint cascade
            # threshold for both calls so the route is not silently changed
            # between the initial decision and the verifier off-ramp.
            config_path = Path(verifier_artifact_dir) / "config.json"
            config = json.loads(config_path.read_text(encoding="utf-8"))
            alpha = float(config["alpha_cascade_default"])
        self._options["alpha"] = float(alpha)
        if tau is not None:
            self._options["tau"] = tau
        self._weak_model = weak_model
        self._strong_model = strong_model

    def decide(self, context: DecisionContext):
        from adapter_lab.contract import EvaluationRequest

        if (context.request.weak_model_id, context.request.strong_model_id) != (
            self._weak_model, self._strong_model
        ):
            return Abort("request model pair does not match the native LRE strategy configuration")

        if not context.history:
            result = self._adapter.evaluate(EvaluationRequest(
                input={"query_embedding": self._query_embedding},
                options={**self._options, "operation": "route"},
                request_id=context.request.request_id,
            ))
            selected = result.output["selected_model"]
            if selected not in (self._weak_model, self._strong_model):
                return Abort("native router selected a model outside the configured pair")
            return Call(selected, "selected by native LLM Routing Engine RouterGate")

        latest = context.history[-1]
        if latest.model_id == self._strong_model:
            return Accept("strong tier completed; native LRE verifier is weak-tier off-ramp")

        if latest.model_id != self._weak_model:
            return Abort("latest model is outside the configured LRE pair")

        answer_embedding = self._answer_embedder(latest.output)
        result = self._adapter.evaluate(EvaluationRequest(
            input={
                "query_embedding": self._query_embedding,
                "answer_embedding": answer_embedding,
            },
            options={**self._options, "operation": "cascade"},
            request_id=context.request.request_id,
        ))
        if result.output["escalated"]:
            return Call(self._strong_model, "native LRE VerifierParams rejected weak answer")
        return Accept("native LRE VerifierParams accepted weak answer")
