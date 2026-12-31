"""Provider-neutral contracts for model cascade execution."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Mapping, Protocol, TypeAlias
import math

# Closed vocabulary of terminal run states. Every run ends in exactly one.
#   success      - a strategy accepted an answer produced by a model call.
#   failed       - a strategy, adapter, model or response contract error occurred.
#   aborted      - a strategy policy aborted the run, or the caller cancelled it.
#   timeout      - a per-call or run-level time limit expired.
#   inconclusive - a budget limit stopped the run before an answer was accepted,
#                  or a cost could not be verified against the budget.
TERMINAL_STATUSES = ("success", "failed", "aborted", "timeout", "inconclusive")


@dataclass(frozen=True)
class RunRequest:
    task: str
    weak_model_id: str
    strong_model_id: str
    max_calls: int = 2
    max_depth: int = 2
    max_cost: float | None = None
    max_elapsed_ms: float | None = None
    call_timeout_ms: float | None = None
    request_id: str = ""
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.task.strip():
            raise ValueError("task must not be empty")
        if not self.weak_model_id.strip() or not self.strong_model_id.strip():
            raise ValueError("model ids must not be empty")
        if self.max_calls < 1 or self.max_depth < 1:
            raise ValueError("max_calls and max_depth must be positive")
        for name in ("max_cost", "max_elapsed_ms", "call_timeout_ms"):
            value = getattr(self, name)
            if value is not None and (not math.isfinite(value) or value < 0):
                raise ValueError(f"{name} must be finite and non-negative")


@dataclass(frozen=True)
class ModelResponse:
    output: str
    input_tokens: int = 0
    output_tokens: int = 0
    cost: float | None = None
    cost_source: str = "unknown"
    duration_ms: float = 0.0
    metadata: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.output, str):
            raise ValueError("model output must be a string")
        if self.input_tokens < 0 or self.output_tokens < 0:
            raise ValueError("token counts must be non-negative")
        if self.cost is not None and (not math.isfinite(self.cost) or self.cost < 0):
            raise ValueError("cost must be finite and non-negative")
        if not math.isfinite(self.duration_ms) or self.duration_ms < 0:
            raise ValueError("duration_ms must be finite and non-negative")
        if not self.cost_source.strip():
            raise ValueError("cost_source must not be empty")


@dataclass(frozen=True)
class ModelCall:
    model_id: str
    output: str
    depth: int
    input_tokens: int
    output_tokens: int
    cost: float | None
    cost_source: str
    duration_ms: float


@dataclass(frozen=True)
class DecisionContext:
    request: RunRequest
    available_model_ids: tuple[str, ...]
    history: tuple[ModelCall, ...]
    spent_cost: float
    cost_known: bool
    elapsed_ms: float


@dataclass(frozen=True)
class Call:
    model_id: str
    reason: str
    # Prompt for this call only. None sends ``RunRequest.task`` unchanged; a
    # strategy sets it to pass context, such as a rejected answer, to a tier.
    task: str | None = None


@dataclass(frozen=True)
class Retry:
    model_id: str
    reason: str


@dataclass(frozen=True)
class Accept:
    reason: str


@dataclass(frozen=True)
class Abort:
    reason: str


Action: TypeAlias = Call | Retry | Accept | Abort


class Model(Protocol):
    model_id: str
    estimated_cost: float | None

    def generate(self, task: str) -> ModelResponse: ...


class Strategy(Protocol):
    def decide(self, context: DecisionContext) -> Action: ...


@dataclass(frozen=True)
class TraceEvent:
    sequence: int
    event: str
    model_id: str | None = None
    reason: str = ""
    output: str | None = None
    cost: float | None = None


@dataclass(frozen=True)
class RunResult:
    request_id: str
    status: str
    final_answer: str | None
    calls: tuple[ModelCall, ...]
    trace: tuple[TraceEvent, ...]
    total_cost: float | None
    elapsed_ms: float
    reason: str
