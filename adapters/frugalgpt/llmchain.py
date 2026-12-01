"""Adapter for FrugalGPT's precomputed-response LLMChain policy.

This deliberately wraps LLMChain.predict only. It does not call model APIs,
train scorers, or train a cascade; callers supply the upstream response cache,
scores, and an already selected chain/threshold strategy.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any
import time

from adapter_lab.contract import AdapterManifest, EvaluationRequest, EvaluationResult


FRUGALGPT_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"


class FrugalGPTLLMChainAdapter:
    """Execute FrugalGPT's native LLMChain.predict over cached model outputs."""

    def __init__(self) -> None:
        self._manifest = AdapterManifest(
            adapter_id="frugalgpt.llmchain.predict",
            project="stanford-futuredata/FrugalGPT",
            module="src/FrugalGPT/llmchain.py:LLMChain.predict",
            version=FRUGALGPT_COMMIT,
            capabilities=("cached-response-policy", "chain-selection"),
        )

    @property
    def manifest(self) -> AdapterManifest:
        return self._manifest

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult:
        started = time.monotonic()
        started_input = request.input
        responses = started_input.get("responses")
        scores = started_input.get("scores")
        if not isinstance(responses, Mapping) or not responses:
            raise ValueError("input.responses must be a non-empty model-to-response mapping")
        if not isinstance(scores, Mapping) or not scores:
            raise ValueError("input.scores must be a non-empty model-to-score mapping")

        model_ids = request.options.get("model_ids")
        thresholds = request.options.get("thresholds")
        if not isinstance(model_ids, list) or not model_ids or not all(
            isinstance(item, str) and item for item in model_ids
        ):
            raise ValueError("options.model_ids must be a non-empty list of model IDs")
        if len(set(model_ids)) != len(model_ids):
            raise ValueError("options.model_ids must not contain duplicates")
        if not isinstance(thresholds, list) or len(thresholds) != len(model_ids):
            raise ValueError("options.thresholds must contain one threshold per model")
        if not all(isinstance(item, (int, float)) for item in thresholds):
            raise ValueError("options.thresholds must contain numeric values")
        missing = [model for model in model_ids if model not in responses or model not in scores]
        if missing:
            raise ValueError(f"responses and scores are missing model IDs: {missing}")

        # Import lazily so the lab and its other adapters do not require
        # FrugalGPT's heavyweight optional dependency stack.
        try:
            from FrugalGPT.llmchain import LLMChain
        except ImportError as exc:
            raise RuntimeError(
                "FrugalGPT is not installed in the adapter environment; "
                "install the pinned upstream revision and its dependencies"
            ) from exc

        chain = LLMChain(
            metric=str(request.options.get("metric", "em")),
            L_max=len(model_ids),
        )
        # Supply an already selected strategy. LLMChain.predict is the
        # upstream operation under test; no strategy training is implied.
        chain.model_ids = list(model_ids)
        chain.thres = list(thresholds)
        result = chain.predict(dict(responses), dict(scores))
        if not isinstance(result, dict) or not isinstance(result.get("answer"), dict):
            raise RuntimeError("FrugalGPT LLMChain.predict returned an unexpected result")
        return EvaluationResult(
            output=result,
            adapter_id=self.manifest.adapter_id,
            duration_ms=(time.monotonic() - started) * 1000,
            metadata={
                "upstream_commit": FRUGALGPT_COMMIT,
                "upstream_operation": "LLMChain.predict",
                "strategy_source": "request.options",
                "model_ids": list(model_ids),
                "semantic_scope": "cached responses only; no model API calls or training",
            },
        )

    def close(self) -> None:
        return None
