"""Convert completed native harness responses into Phase 3 run records.

No costs or answer sources are inferred: every call must carry an explicitly
provider-reported actual cost. The final answer source is the last recorded
call, matching CascadeEngine Accept behavior and the pinned FrugalGPT loop.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from typing import Any

from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR


class RunRecordError(ValueError):
    """Raised when a harness response cannot safely become an evaluator record."""


def _field(value: Any, name: str) -> Any:
    if isinstance(value, Mapping):
        return value.get(name)
    return getattr(value, name, None)


def to_evaluator_run_record(query_id: str, response: Any) -> dict[str, Any]:
    """Normalize one completed HarnessResponse to the strict evaluator schema.

    query_id must come from the frozen RouterBench row, not a generated request
    ID. Missing costs, estimated costs, unsupported trace scopes, failed runs,
    and model IDs outside the frozen pair are rejected.
    """
    if not isinstance(query_id, str) or len(query_id) != 64 or any(
        char not in "0123456789abcdef" for char in query_id
    ):
        raise RunRecordError("query_id must be a lowercase SHA-256 hex digest")

    if _field(response, "status") != "completed":
        raise RunRecordError("only completed harness responses can be evaluated")
    trace_scope = _field(response, "trace_scope")
    if trace_scope not in {
        "engine_decisions_and_model_calls",
        "native_model_calls_only",
    }:
        raise RunRecordError("harness response has an unsupported or incomplete trace scope")

    raw_calls = _field(response, "model_calls")
    if not isinstance(raw_calls, (list, tuple)) or not raw_calls:
        raise RunRecordError("completed harness response has no model-call trace")

    calls = []
    for index, raw_call in enumerate(raw_calls, 1):
        model_id = _field(raw_call, "model_id")
        if not isinstance(model_id, str) or model_id not in EXPECTED_MODEL_PAIR.values():
            raise RunRecordError(f"call {index} has a model ID outside the frozen pair")
        if _field(raw_call, "cost_source") != "provider-reported":
            raise RunRecordError(f"call {index} cost is not explicitly provider-reported")
        cost = _field(raw_call, "cost")
        if (
            isinstance(cost, bool)
            or not isinstance(cost, (int, float))
            or not math.isfinite(float(cost))
            or cost < 0
        ):
            raise RunRecordError(f"call {index} has no finite non-negative actual cost")
        calls.append({"model_id": model_id, "actual_cost": float(cost)})

    answer = _field(response, "final_answer")
    if not isinstance(answer, str) or not answer.strip():
        raise RunRecordError("completed harness response has no non-empty final answer")

    # CascadeEngine accepts the output of calls[-1]. The pinned FrugalGPT
    # LLMCascade loop returns res from its final provider invocation.
    answer_model_id = calls[-1]["model_id"]
    return {
        "query_id": query_id,
        "status": "completed",
        "calls": calls,
        "answer_model_id": answer_model_id,
    }
