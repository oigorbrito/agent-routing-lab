"""Offline factory for scripts/run_harness.py. No provider, credential or cost.

    python scripts/run_harness.py --factory examples.offline_cli.factory:build_run \\
        --trace-db runs/offline-trace.sqlite

Two deterministic fixture models sit behind CascadeEngine. The weak model answers
"draft answer", the verifier rejects it, and the run escalates once to the strong
model, which answers "final answer" and is accepted. Every model is a local function
in this file, so the run performs no network I/O and always yields the same result.
"""
from __future__ import annotations

from cascade.contracts import ModelResponse, RunRequest
from cascade.strategies import WeakFirstStrategy
from harness import CascadeBinding, HarnessRuntime, ModelBinding

WEAK_MODEL_ID = "offline-weak"
STRONG_MODEL_ID = "offline-strong"
ACCEPTED_ANSWER = "final answer"
WEAK_ESTIMATE = 0.001
STRONG_ESTIMATE = 0.01


def _fixture(answer: str, cost: float):
    def generate(task: str) -> ModelResponse:
        return ModelResponse(
            output=answer, input_tokens=len(task.split()), output_tokens=len(answer.split()),
            cost=cost, cost_source="offline-fixture", duration_ms=0.0,
        )
    return generate


def build_run() -> tuple[HarnessRuntime, RunRequest]:
    strategy = WeakFirstStrategy(lambda task, answer: answer == ACCEPTED_ANSWER)
    runtime = HarnessRuntime(
        models={
            WEAK_MODEL_ID: ModelBinding(WEAK_MODEL_ID, _fixture("draft answer", WEAK_ESTIMATE), WEAK_ESTIMATE),
            STRONG_MODEL_ID: ModelBinding(STRONG_MODEL_ID, _fixture(ACCEPTED_ANSWER, STRONG_ESTIMATE),
                                          STRONG_ESTIMATE),
        },
        cascade=CascadeBinding(strategy=strategy),
        execution_path="cascade",
    )
    request = RunRequest(
        task="Summarise the offline fixture report.",
        weak_model_id=WEAK_MODEL_ID,
        strong_model_id=STRONG_MODEL_ID,
        request_id="offline-cli-example",
        max_calls=3,
    )
    return runtime, request
