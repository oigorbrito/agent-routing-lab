"""One assembly point for the frozen native modules.

The harness owns registration and wiring only. LRE's native gates make routing
and verifier decisions; CascadeEngine owns the LRE execution lifecycle.
FrugalGPT's LLMCascade remains a separate native execution path because it
already owns its own cascade lifecycle and must not be stacked with CascadeEngine.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import time
import uuid
from typing import Any, Callable, Literal

from adapter_lab.contract import Adapter, EvaluationResult
from adapters.llm_routing_engine.router import LLMRoutingEngineAdapter
from cascade.contracts import ModelResponse, RunRequest, RunResult
from cascade.guard import CancellationToken, ModelCallCancelled, ModelCallTimeout
from cascade.engine import CascadeEngine
from cascade.strategies import LLMRoutingEngineStrategy
from observability import SqliteRunStore, observed_run

ExecutionPath = Literal["lre", "frugalgpt", "cascade"]
_TRACEABLE_PATHS = ("lre", "cascade")


@dataclass(frozen=True)
class HarnessResponse:
    """Stable outer response; trace_scope describes native trace completeness.

    trace_run_id is the identifier of the run persisted in the trace store, or
    None when no trace store is attached (or the path has no engine trace).
    """
    execution_path: ExecutionPath
    request_id: str
    status: str
    final_answer: str | None
    total_cost: float | None
    elapsed_ms: float
    reason: str
    model_calls: tuple[Mapping[str, Any], ...]
    trace: tuple[Mapping[str, Any], ...]
    trace_scope: str
    trace_run_id: str | None = None


@dataclass(frozen=True)
class CascadeBinding:
    """A caller-supplied strategy run by CascadeEngine over the registered models.

    The path needs no provider, artifact or network: every model is a caller
    binding, so offline fixtures exercise exactly the production code path.
    """
    strategy: Any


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

    Set execution_path to "lre" or "frugalgpt" to use the unified run() entry
    point. The lower-level run_lre()/run_frugalgpt() methods remain available
    for callers that deliberately dispatch outside the runtime.

    No training, dataset evaluation, benchmark, or implicit provider bootstrap
    occurs here. Dependencies and artifacts are injected by the caller.
    """

    def __init__(
        self,
        *,
        models: Mapping[str, ModelBinding],
        lre: LREBindings | None = None,
        frugalgpt: NativeFrugalGPTBinding | None = None,
        cascade: CascadeBinding | None = None,
        execution_path: ExecutionPath | None = None,
        trace_store: SqliteRunStore | None = None,
    ) -> None:
        if execution_path not in (None, "lre", "frugalgpt", "cascade"):
            raise ValueError("execution_path must be 'lre', 'frugalgpt' or 'cascade'")
        if execution_path == "lre" and lre is None:
            raise ValueError("execution_path='lre' requires LRE bindings")
        if execution_path == "frugalgpt" and frugalgpt is None:
            raise ValueError("execution_path='frugalgpt' requires FrugalGPT bindings")
        if execution_path == "cascade" and cascade is None:
            raise ValueError("execution_path='cascade' requires a CascadeBinding")
        if trace_store is not None and execution_path == "frugalgpt":
            raise ValueError("trace_store is supported for execution_path 'lre' and 'cascade' only")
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
        self._cascade = cascade
        self._execution_path = execution_path
        self._trace_store = trace_store
        self._lre_adapter = LLMRoutingEngineAdapter() if lre is not None else None
        self._closed = False

        if lre is not None:
            required = {lre.weak_model_id, lre.strong_model_id}
            missing = required.difference(self._models)
            if missing:
                raise ValueError(f"missing model bindings: {sorted(missing)}")
            if not callable(lre.answer_embedder):
                raise TypeError("LRE answer_embedder must be callable")
            if not lre.query_embedding:
                raise ValueError("LRE query_embedding must not be empty")
            if not lre.router_artifact_dir or not lre.verifier_artifact_dir:
                raise ValueError("LRE router and verifier artifact paths are required")

    @property
    def execution_path(self) -> ExecutionPath | None:
        return self._execution_path

    def attach_trace_store(self, store: SqliteRunStore) -> None:
        """Persist every subsequent lre/cascade run to ``store``. Raises for frugalgpt."""
        self._ensure_open()
        if self._execution_path not in _TRACEABLE_PATHS:
            raise ValueError("trace_store is supported for execution_path 'lre' and 'cascade' only")
        self._trace_store = store

    def run(
        self,
        request: RunRequest | Mapping[str, Any],
        cancel: CancellationToken | None = None,
    ) -> HarnessResponse:
        """Dispatch through the explicitly configured native execution path.

        Every return value carries one terminal status from TERMINAL_STATUSES.
        Configuration and input-validation errors still raise to the caller.
        Execution errors inside an adapter become ``failed``; time limits become
        ``timeout``; cancellation becomes ``aborted``.
        """
        self._ensure_open()
        if self._execution_path is None:
            raise RuntimeError(
                "configure execution_path='lre' or 'frugalgpt' before calling run()"
            )
        if self._execution_path in ("lre", "cascade"):
            if not isinstance(request, RunRequest):
                raise TypeError(f"the {self._execution_path} path requires cascade.RunRequest")
            run_id = uuid.uuid4().hex if self._trace_store is not None else None
            try:
                if self._execution_path == "lre":
                    result, run_id = self._execute(self._lre_strategy(), request, cancel, run_id)
                else:
                    # __init__ refuses execution_path='cascade' without a CascadeBinding.
                    assert self._cascade is not None
                    result, run_id = self._execute(self._cascade.strategy, request, cancel, run_id)
            except (ValueError, TypeError):
                raise
            except Exception as exc:
                return HarnessResponse(
                    execution_path=self._execution_path, request_id=request.request_id, status="failed",
                    final_answer=None, total_cost=None, elapsed_ms=0.0,
                    reason=f"{type(exc).__name__}: {exc}", model_calls=(), trace=(),
                    trace_scope="engine_decisions_and_model_calls", trace_run_id=run_id,
                )
            return self._engine_response(self._execution_path, result, run_id)
        if not isinstance(request, Mapping):
            raise TypeError("the FrugalGPT path requires a mapping with query")
        request_id = request.get("request_id", "")
        if not isinstance(request_id, str):
            raise TypeError("FrugalGPT request_id must be a string")
        started = time.monotonic()
        if cancel is not None and cancel.cancelled:
            return HarnessResponse(
                execution_path="frugalgpt", request_id=request_id, status="aborted",
                final_answer=None, total_cost=None, elapsed_ms=0.0,
                reason="cancelled by caller before start", model_calls=(), trace=(),
                trace_scope="native_model_calls_only",
            )
        try:
            frugal_result = self.run_frugalgpt(request, cancel)
        except ModelCallTimeout as exc:
            return self._frugalgpt_failure(request_id, started, "timeout", str(exc))
        except ModelCallCancelled as exc:
            return self._frugalgpt_failure(request_id, started, "aborted", str(exc))
        except Exception as exc:
            return self._frugalgpt_failure(request_id, started, "failed", f"{type(exc).__name__}: {exc}")
        output = frugal_result.output if isinstance(frugal_result.output, Mapping) else {}
        raw_cost = output.get("cost")
        cost = float(raw_cost) if isinstance(raw_cost, (int, float)) else None
        adapter_trace = frugal_result.metadata.get("provider_call_trace", ())
        return HarnessResponse(
            execution_path="frugalgpt", request_id=request_id,
            status="success", final_answer=output.get("answer"),
            total_cost=cost, elapsed_ms=(time.monotonic() - started) * 1000,
            reason="native FrugalGPT cascade completed",
            model_calls=tuple(adapter_trace),
            trace=tuple(adapter_trace), trace_scope="native_model_calls_only",
        )

    def _frugalgpt_failure(self, request_id: str, started: float, status: str, reason: str) -> HarnessResponse:
        adapter = self._frugalgpt.adapter if self._frugalgpt is not None else None
        adapter_trace = getattr(adapter, "trace", ())
        return HarnessResponse(
            execution_path="frugalgpt", request_id=request_id, status=status,
            final_answer=None, total_cost=None,
            elapsed_ms=(time.monotonic() - started) * 1000,
            reason=reason, model_calls=tuple(adapter_trace),
            trace=tuple(adapter_trace), trace_scope="native_model_calls_only",
        )

    def run_lre(self, request: RunRequest, cancel: CancellationToken | None = None) -> RunResult:
        """Run the LRE RouterGate/VerifierParams strategy inside CascadeEngine."""
        self._ensure_open()
        result, _ = self._execute(self._lre_strategy(), request, cancel, None)
        return result

    def _lre_strategy(self):
        if self._lre is None or self._lre_adapter is None:
            raise RuntimeError("LRE path was not configured")
        return LLMRoutingEngineStrategy(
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

    def _execute(self, strategy, request: RunRequest, cancel, run_id: str | None):
        """Run the engine, persisting the trace when a store is attached.

        Returns ``(RunResult, run_id_or_None)``. The run is finalized in the store
        even when the engine raises; the exception then propagates.
        """
        if self._trace_store is None:
            return CascadeEngine(self._models, strategy).run(request, cancel), None
        run_id = run_id or uuid.uuid4().hex
        result, run_id = observed_run(self._models, strategy, request, self._trace_store,
                                      run_id=run_id, cancel=cancel)
        return result, run_id

    def _engine_response(self, path: ExecutionPath, result: RunResult, run_id: str | None) -> HarnessResponse:
        from dataclasses import asdict
        return HarnessResponse(
            execution_path=path, request_id=result.request_id,
            status=result.status, final_answer=result.final_answer,
            total_cost=result.total_cost, elapsed_ms=result.elapsed_ms,
            reason=result.reason,
            model_calls=tuple(asdict(call) for call in result.calls),
            trace=tuple(asdict(event) for event in result.trace),
            trace_scope="engine_decisions_and_model_calls",
            trace_run_id=run_id,
        )

    def run_frugalgpt(
        self, request: Mapping[str, Any], cancel: CancellationToken | None = None
    ) -> EvaluationResult:
        """Run FrugalGPT's own LLMCascade; do not wrap it in CascadeEngine."""
        self._ensure_open()
        if self._frugalgpt is None:
            raise RuntimeError("native FrugalGPT path was not configured")
        from adapter_lab.contract import EvaluationRequest

        query = request.get("query")
        request_id = request.get("request_id", "")
        if not isinstance(query, str) or not query.strip():
            raise ValueError("FrugalGPT request must contain a non-empty query")
        options: dict[str, Any] = {"genparams": self._frugalgpt.genparams}
        if request.get("call_timeout_ms") is not None:
            options["call_timeout_ms"] = request["call_timeout_ms"]
        if cancel is not None:
            options["cancel_token"] = cancel
        return self._frugalgpt.adapter.evaluate(EvaluationRequest(
            input={"query": query},
            options=options,
            request_id=request_id,
        ))

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("harness runtime is closed")

    def close(self) -> None:
        """Release adapter-owned resources; provider lifecycle stays caller-owned."""
        if self._closed:
            return
        if self._lre_adapter is not None:
            self._lre_adapter.close()
        if self._frugalgpt is not None:
            self._frugalgpt.adapter.close()
        self._closed = True

    def __enter__(self) -> "HarnessRuntime":
        self._ensure_open()
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()
