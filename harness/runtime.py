"""One assembly point for the frozen native modules.

The harness owns registration and wiring only. LRE's native gates make routing
and verifier decisions; CascadeEngine owns the LRE execution lifecycle.
FrugalGPT's LLMCascade remains a separate native execution path because it
already owns its own cascade lifecycle and must not be stacked with CascadeEngine.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Mapping

from adapter_lab.contract import Adapter
from adapters.llm_routing_engine.router import LLMRoutingEngineAdapter
from cascade.contracts import Model, ModelResponse, RunRequest, RunResult
from cascade.engine import CascadeEngine
from cascade.strategies import LLMRoutingEngineStrategy


@dataclass(frozen=True)
class ModelBinding:
    """One provider/model endpoint registered under a stable model ID."""
    model_id: str
    generate: Callable[[str], ModelResponse]
    estimated_cost: float | None = None


class CallableModel:
    """Bridge a caller-owned model callable into the engine's Model protocol."""
    def __init__(self, binding: ModelBinding) -> None:
        if not binding.model_id.strip():
            raise ValueError("model_id must not be empty")
        if not callable(binding.generate):
            raise TypeError("generate must be callable")
        self.model_id = binding.model_id
        self.estimated_cost = binding.estimated_cost
        self._generate = binding.generate

    def generate(self, task: str) -> ModelResponse:
        response = self._generate(task)
        if not isinstance(response, ModelResponse):
            raise TypeError(
                f"model {self.model_id!r} must return cascade.ModelResponse"
            )
        return response


@dataclass(frozen=True)
class LREBindings:
    """All non-provider inputs required by the native LRE decision modules."""
    query_embedding: tuple[float, ...]
    answer_embedder: Callable[[str], Any]
    router_artifact_dir: str
    verifier_artifact_dir: str
    weak_model_id: str
    strong_model_id: str
    alpha: float | None = None
    tau: float | None = None


@dataclass(frozen=True)
class NativeFrugalGPTBinding:
    """Already-loaded native FrugalGPT cascade and its provider bridge inputs."""
    adapter: Adapter
    genparams: Any


class HarnessRuntime:
    """Compose the frozen module adapters into explicit execution paths.

    No training, evaluation dataset, benchmark, or implicit provider bootstrap
    occurs in this class. Dependencies and artifacts are injected by the caller.
    """
    def __init__(
        self,
        *,
        models: Mapping[str, ModelBinding],
        lre: LREBindings | None = None,
        frugalgpt: NativeFrugalGPTBinding | None = None,
    ) -> None:
        if not models and lre is not None:
            raise ValueError("LRE execution requires at least one model binding")
        self._models = {
            model_id: CallableModel(binding)
            for model_id, binding in models.items()
        }
        if any(model_id != binding.model_id for model_id, binding in models.items()):
            raise ValueError("model registry key must match ModelBinding.model_id")
        self._lre = lre
        self._frugalgpt = frugalgpt
        self._lre_adapter = LLMRoutingEngineAdapter() if lre is not None else None

        if lre is not None:
            required = {lre.weak_model_id, lre.strong_model_id}
            missing = required.difference(self._models)
            if missing:
                raise ValueError(f"missing model bindings: {sorted(missing)}")
            if not callable(lre.answer_embedder):
                raise TypeError("LRE answer_embedder must be callable")
            if not lre.query_embedding:
                raise ValueError("LRE query_embedding must not be empty")

    def run_lre(self, request: RunRequest) -> RunResult:
        """Run the LRE RouterGate/VerifierParams strategy inside CascadeEngine."""
        if self._lre is None or self._lre_adapter is None:
            raise RuntimeError("LRE path was not configured")
        strategy = LLMRoutingEngineStrategy(
            self._lre_adapter,
            query_embedding=self._lre.query_embedding,
            answer_embedder=self._lre.answer_embedder,
            router_artifact_dir=self._lre.router_artifact_dir,
            verifier_artifact_dir=self._lre.verifier_artifact_dir,
            weak_model=self._lre.weak_model_id,
            strong_model=self._lre.strong_model_id,
            alpha=self._lre.alpha,
            tau=self._lre.tau,
        )
        return CascadeEngine(self._models, strategy).run(request)

    def run_frugalgpt(self, request):
        """Run FrugalGPT's own LLMCascade; do not wrap it in CascadeEngine."""
        if self._frugalgpt is None:
            raise RuntimeError("native FrugalGPT path was not configured")
        from adapter_lab.contract import EvaluationRequest

        query = request.get("query") if isinstance(request, Mapping) else None
        request_id = request.get("request_id", "") if isinstance(request, Mapping) else ""
        if not isinstance(query, str) or not query.strip():
            raise ValueError("FrugalGPT request must contain a non-empty query")
        return self._frugalgpt.adapter.evaluate(EvaluationRequest(
            input={"query": query},
            options={"genparams": self._frugalgpt.genparams},
            request_id=request_id,
        ))

    def close(self) -> None:
        """Release adapter-owned resources; provider lifecycle stays caller-owned."""
        if self._lre_adapter is not None:
            self._lre_adapter.close()
        if self._frugalgpt is not None:
            self._frugalgpt.adapter.close()
