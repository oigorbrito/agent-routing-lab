"""Adapter for the native router and verifier gates in LLM Routing Engine.

The adapter consumes caller-supplied embeddings and the upstream's committed
model artifacts. It does not embed text, call model providers, run the gateway,
or execute the upstream cache.
"""
from __future__ import annotations

from pathlib import Path
import importlib
import math
import time
from numbers import Real

from adapter_lab.contract import AdapterManifest, EvaluationRequest, EvaluationResult


LLM_ROUTING_ENGINE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"


def _load_native_modules():
    """Load only the two native decision modules; no FastAPI/provider imports."""
    router_module = importlib.import_module("gateway.router")
    return router_module.RouterGate


def _embedding(value, name: str) -> tuple[float, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError(f"input.{name} must be a non-empty one-dimensional embedding")
    if not all(isinstance(item, Real) and math.isfinite(float(item)) for item in value):
        raise ValueError(f"input.{name} must contain only finite numeric values")
    return tuple(float(item) for item in value)


class LLMRoutingEngineAdapter:
    """Expose native route-only and route-then-verify decisions."""

    def __init__(self) -> None:
        self._manifest = AdapterManifest(
            adapter_id="llm-routing-engine.native-gates",
            project="mangnit/llm-routing-engine",
            module="gateway/router.py:RouterGate.decide; routing/verifier.py:VerifierParams.score",
            version=LLM_ROUTING_ENGINE_COMMIT,
            capabilities=("predictive-router", "cascade-verifier", "precomputed-embeddings"),
        )

    @property
    def manifest(self) -> AdapterManifest:
        return self._manifest

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        started = time.monotonic()
        operation = request.options.get("operation", "route")
        if operation not in ("route", "cascade"):
            raise ValueError("options.operation must be 'route' or 'cascade'")

        query_vector = _embedding(request.input.get("query_embedding"), "query_embedding")
        router_dir = request.options.get("router_artifact_dir")
        if not isinstance(router_dir, str) or not router_dir:
            raise ValueError("options.router_artifact_dir must identify the upstream router artifacts")

        # NumPy is an upstream runtime dependency; keep manifest/validation-only
        # use of this adapter free from optional numerical packages.
        import numpy as np

        query_array = np.asarray(query_vector, dtype=np.float32)
        RouterGate = _load_native_modules()
        alpha = request.options.get("alpha")
        verifier_dir = request.options.get("verifier_artifact_dir")
        verifier_config = None
        if operation == "cascade":
            if not isinstance(verifier_dir, str) or not verifier_dir:
                raise ValueError("options.verifier_artifact_dir is required for cascade operation")
            verifier_config = __import__("json").loads((Path(verifier_dir) / "config.json").read_text())
            # Match gateway.app._build_gates: joint cascade alpha takes
            # precedence over router-only alpha when the cascade is enabled.
            if alpha is None:
                alpha = verifier_config.get("alpha_cascade_default")
        router = RouterGate.load(
            Path(router_dir),
            alpha=float(alpha) if alpha is not None else None,
            weak_model=str(request.options.get("weak_model", "")),
            strong_model=str(request.options.get("strong_model", "")),
        )
        routed_tier, probability = router.decide(query_array)
        selected_model = router.strong_model if routed_tier == "strong" else router.weak_model

        output = {
            "routed_tier": routed_tier,
            "tier": routed_tier,
            "selected_model": selected_model,
            "router_probability": probability,
            "router_alpha": router.alpha,
            "verifier_score": None,
            "verifier_tau": None,
            "escalated": False,
        }

        if operation == "cascade" and routed_tier == "weak":
            # Both were checked above for the cascade operation.
            assert isinstance(verifier_dir, str) and verifier_config is not None
            answer_array = np.asarray(
                _embedding(request.input.get("answer_embedding"), "answer_embedding"), dtype=np.float32
            )
            VerifierParams = importlib.import_module("routing.verifier").VerifierParams
            verifier = VerifierParams.load(Path(verifier_dir))
            if verifier.feature_dim % 4 or query_array.size != verifier.feature_dim // 4:
                raise ValueError("query and answer embedding dimensions do not match verifier artifacts")
            if answer_array.size != query_array.size:
                raise ValueError("query_embedding and answer_embedding dimensions must match")
            score = float(verifier.score(query_array, answer_array)[0])
            tau = float(request.options.get("tau", verifier_config["tau_default"]))
            output["verifier_tau"] = tau
            escalated = score < tau
            output.update({
                "tier": "strong" if escalated else "weak",
                "selected_model": router.strong_model if escalated else router.weak_model,
                "verifier_score": score,
                "escalated": escalated,
            })

        return EvaluationResult(
            output=output,
            adapter_id=self.manifest.adapter_id,
            duration_ms=(time.monotonic() - started) * 1000,
            metadata={
                "upstream_commit": LLM_ROUTING_ENGINE_COMMIT,
                "operation": operation,
                "native_router_operation": "gateway.router.RouterGate.decide",
                "native_verifier_operation": (
                    "routing.verifier.VerifierParams.score"
                    if operation == "cascade" and routed_tier == "weak" else None
                ),
                "embedding_source": "caller-supplied",
                "artifact_source": "pinned-upstream-commit",
                "semantic_scope": (
                    "decision gates only; no text embedding, model generation, provider calls, "
                    "semantic cache, or FastAPI gateway"
                ),
            },
        )

    def close(self) -> None:
        return None
