"""End-to-end composition: native LRE router/verifier + generic cascade engine.

The gates and their committed weights are real upstream code/artifacts. Model
calls are deterministic fixtures so this test validates orchestration without
provider API credentials or spend.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from adapter_lab.contract import EvaluationRequest
from adapters.llm_routing_engine import LLMRoutingEngineAdapter
from cascade import CascadeEngine, LLMRoutingEngineStrategy, RunRequest
from cascade.testing import FakeModel


UPSTREAM = Path("upstream/llm-routing-engine")
ROUTER_ARTIFACTS = UPSTREAM / "artifacts" / "router"
VERIFIER_ARTIFACTS = UPSTREAM / "artifacts" / "verifier"


class FrankensteinCompositionLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROUTER_ARTIFACTS / "weights.npz").is_file():
            raise RuntimeError("pinned upstream router weights are missing")
        if not (VERIFIER_ARTIFACTS / "weights.npz").is_file():
            raise RuntimeError("pinned upstream verifier weights are missing")
        from gateway.router import RouterGate

        cls.native_router = RouterGate.load(ROUTER_ARTIFACTS)
        weights = cls.native_router._params.w
        norm = float(np.linalg.norm(weights))
        if norm <= 0:
            raise RuntimeError("pinned router weights are zero")
        positive = (weights / norm).astype(np.float32)
        negative = -positive
        cls.query = min(
            (positive, negative),
            key=lambda vector: cls.native_router.prob_strong(vector),
        )
        cls.probability = cls.native_router.prob_strong(cls.query)
        cls.alpha = min(1.0, cls.probability + 1e-5)
        cls.adapter = LLMRoutingEngineAdapter()
        cls.answer = np.zeros_like(cls.query)

    def strategy(self, tau, query=None):
        query = self.query if query is None else query
        return LLMRoutingEngineStrategy(
            self.adapter,
            query_embedding=query.tolist(),
            answer_embedder=lambda _answer: tuple(self.answer.tolist()),
            router_artifact_dir=str(ROUTER_ARTIFACTS),
            verifier_artifact_dir=str(VERIFIER_ARTIFACTS),
            weak_model=self.native_router.weak_model,
            strong_model=self.native_router.strong_model,
            alpha=self.alpha,
            tau=tau,
        )

    def run_engine(self, tau, query=None):
        weak_id = self.native_router.weak_model
        strong_id = self.native_router.strong_model
        engine = CascadeEngine(
            {
                weak_id: FakeModel(weak_id, ["weak answer"], estimated_cost=0.001),
                strong_id: FakeModel(strong_id, ["strong answer"], estimated_cost=0.02),
            },
            self.strategy(tau, query=query),
        )
        return engine.run(RunRequest(
            task="a fixed integration probe",
            weak_model_id=weak_id,
            strong_model_id=strong_id,
            max_calls=2,
            max_depth=2,
            max_cost=0.05,
        ))

    def test_strategy_uses_joint_cascade_alpha_for_both_native_decisions(self):
        import json

        config = json.loads((VERIFIER_ARTIFACTS / "config.json").read_text())
        strategy = LLMRoutingEngineStrategy(
            self.adapter,
            query_embedding=self.query.tolist(),
            answer_embedder=lambda _answer: tuple(self.answer.tolist()),
            router_artifact_dir=str(ROUTER_ARTIFACTS),
            verifier_artifact_dir=str(VERIFIER_ARTIFACTS),
            weak_model=self.native_router.weak_model,
            strong_model=self.native_router.strong_model,
        )
        self.assertEqual(strategy._options["alpha"], config["alpha_cascade_default"])

    def test_native_router_can_select_strong_tier_before_any_weak_call(self):
        strong_query = -self.query
        probability = self.native_router.prob_strong(strong_query)
        self.assertGreater(probability, self.alpha)
        result = self.run_engine(tau=0.0, query=strong_query)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "strong answer")
        self.assertEqual(
            [call.model_id for call in result.calls],
            [self.native_router.strong_model],
        )
        self.assertAlmostEqual(result.total_cost, 0.02)

    def test_native_router_and_verifier_compose_with_engine_without_escalation(self):
        result = self.run_engine(tau=0.0)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "weak answer")
        self.assertEqual(len(result.calls), 1)
        self.assertEqual(result.calls[0].model_id, self.native_router.weak_model)
        self.assertAlmostEqual(result.total_cost, 0.001)

    def test_native_verifier_rejection_escalates_through_engine(self):
        probe = self.adapter.evaluate(EvaluationRequest(
            input={
                "query_embedding": self.query.tolist(),
                "answer_embedding": self.answer.tolist(),
            },
            options={
                "operation": "cascade",
                "router_artifact_dir": str(ROUTER_ARTIFACTS),
                "verifier_artifact_dir": str(VERIFIER_ARTIFACTS),
                "weak_model": self.native_router.weak_model,
                "strong_model": self.native_router.strong_model,
                "alpha": self.alpha,
                "tau": 0.0,
            },
        ))
        score = probe.output["verifier_score"]
        self.assertIsNotNone(score)
        self.assertLess(score, 1.0, "probe answer must permit a rejecting threshold")
        result = self.run_engine(tau=min(1.0, score + 1e-5))
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "strong answer")
        self.assertEqual(
            [call.model_id for call in result.calls],
            [self.native_router.weak_model, self.native_router.strong_model],
        )
        self.assertAlmostEqual(result.total_cost, 0.021)


if __name__ == "__main__":
    unittest.main()
