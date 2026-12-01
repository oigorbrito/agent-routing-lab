"""Deterministic test doubles for offline cascade runs."""
from __future__ import annotations

from collections.abc import Sequence

from .contracts import ModelResponse


class FakeModel:
    """A finite, deterministic model fixture; it never performs network I/O."""

    def __init__(
        self,
        model_id: str,
        outputs: Sequence[str | Exception],
        *,
        estimated_cost: float | None,
        actual_cost: float | None = None,
        duration_ms: float = 1.0,
    ) -> None:
        self.model_id = model_id
        self.outputs = list(outputs)
        self.estimated_cost = estimated_cost
        self.actual_cost = estimated_cost if actual_cost is None else actual_cost
        self.duration_ms = duration_ms
        self.calls = 0

    def generate(self, task: str) -> ModelResponse:
        self.calls += 1
        if not self.outputs:
            raise RuntimeError(f"fake model {self.model_id!r} has no queued output")
        output = self.outputs.pop(0)
        if isinstance(output, Exception):
            raise output
        return ModelResponse(
            output=output,
            input_tokens=2,
            output_tokens=3,
            cost=self.actual_cost,
            cost_source="deterministic-fixture",
            duration_ms=self.duration_ms,
            metadata={"task": task},
        )
