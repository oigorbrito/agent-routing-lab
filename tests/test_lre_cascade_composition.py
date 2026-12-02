from __future__ import annotations

import unittest

from adapter_lab.contract import EvaluationResult
from cascade import CascadeEngine, LLMRoutingEngineStrategy, RunRequest
from cascade.testing import FakeModel


class FakeGateAdapter:
    def __init__(self, *, escalated: bool) -> None:
        self.escalated = escalated
        self.operations = []

    def evaluate(self, request):
        operation = request.options["operation"]
        self.operations.append(operation)
        return EvaluationResult(
            output={
                "selected_model": "weak" if operation == "route" else (
                    "strong" if self.escalated else "weak"
                ),
                "escalated": self.escalated if operation == "cascade" else False,
            },
            adapter_id="fake-lre-gates",
            duration_ms=0.1,
        )


class LLMRoutingEngineStrategyTests(unittest.TestCase):
    def make_strategy(self, adapter):
        return LLMRoutingEngineStrategy(
            adapter,
            query_embedding=[0.1, 0.2],
            answer_embedder=lambda answer: (0.3, 0.4),
            router_artifact_dir="router-artifacts",
            verifier_artifact_dir="verifier-artifacts",
            weak_model="weak",
            strong_model="strong",
            alpha=0.5,
        )

    def test_native_gate_decisions_drive_generic_engine_escalation(self):
        adapter = FakeGateAdapter(escalated=True)
        weak = FakeModel("weak", ["weak answer"], estimated_cost=0.001)
        strong = FakeModel("strong", ["strong answer"], estimated_cost=0.02)
        engine = CascadeEngine(
            {"weak": weak, "strong": strong}, self.make_strategy(adapter)
        )
        result = engine.run(RunRequest(
            task="question", weak_model_id="weak", strong_model_id="strong",
            max_calls=2, max_depth=2,
        ))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "strong answer")
        self.assertEqual([call.model_id for call in result.calls], ["weak", "strong"])
        self.assertEqual(adapter.operations, ["route", "cascade"])

    def test_strategy_aborts_if_request_model_pair_drifts(self):
        adapter = FakeGateAdapter(escalated=False)
        engine = CascadeEngine(
            {"weak": FakeModel("weak", ["answer"], estimated_cost=0.001), "strong": FakeModel("strong", ["answer"], estimated_cost=0.02), "different-weak": FakeModel("different-weak", ["unused"], estimated_cost=0.001)},
            self.make_strategy(adapter),
        )
        result = engine.run(RunRequest(
            task="question", weak_model_id="different-weak", strong_model_id="strong",
            max_calls=2, max_depth=2,
        ))
        self.assertEqual(result.status, "aborted")
        self.assertEqual(result.calls, ())
        self.assertEqual(adapter.operations, [])

    def test_native_verifier_acceptance_stops_after_weak_model(self):
        adapter = FakeGateAdapter(escalated=False)
        weak = FakeModel("weak", ["good answer"], estimated_cost=0.001)
        strong = FakeModel("strong", ["unused"], estimated_cost=0.02)
        engine = CascadeEngine(
            {"weak": weak, "strong": strong}, self.make_strategy(adapter)
        )
        result = engine.run(RunRequest(
            task="question", weak_model_id="weak", strong_model_id="strong",
            max_calls=2, max_depth=2,
        ))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "good answer")
        self.assertEqual([call.model_id for call in result.calls], ["weak"])
        self.assertEqual(adapter.operations, ["route", "cascade"])


if __name__ == "__main__":
    unittest.main()
