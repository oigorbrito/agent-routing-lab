"""Live integration against the pinned LLM Routing Engine source and artifacts.

No model providers or embedding model are called. Vectors are supplied by the
fixture; native gate implementations and committed model weights are real.
"""
from __future__ import annotations

import unittest
from pathlib import Path

import numpy as np

from adapter_lab.contract import EvaluationRequest
from adapters.llm_routing_engine import LLMRoutingEngineAdapter


UPSTREAM = Path("upstream/llm-routing-engine")
ROUTER_ARTIFACTS = UPSTREAM / "artifacts" / "router"
VERIFIER_ARTIFACTS = UPSTREAM / "artifacts" / "verifier"


class LLMRoutingEngineLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROUTER_ARTIFACTS / "weights.npz").is_file():
            raise RuntimeError("pinned upstream router weights are missing")
        if not (VERIFIER_ARTIFACTS / "weights.npz").is_file():
            raise RuntimeError("pinned upstream verifier weights are missing")
        from gateway.router import RouterGate

        cls.native_router = RouterGate.load(ROUTER_ARTIFACTS)
        cls.adapter = LLMRoutingEngineAdapter()
        weights = cls.native_router._params.w
        cls.assert_nonzero = float(np.linalg.norm(weights))
        if cls.assert_nonzero <= 0:
            raise RuntimeError("pinned router artifact has zero weights")
        cls.positive = (weights / cls.assert_nonzero).astype(np.float32)
        cls.negative = -cls.positive

    def request(self, query, operation="route", answer=None, tau=None):
        options = {
            "operation": operation,
            "router_artifact_dir": str(ROUTER_ARTIFACTS),
            "verifier_artifact_dir": str(VERIFIER_ARTIFACTS),
        }
        if tau is not None:
            options["tau"] = tau
        data = {"query_embedding": query.tolist()}
        if answer is not None:
            data["answer_embedding"] = answer.tolist()
        return EvaluationRequest(input=data, options=options)

    def test_native_router_executes_both_sides_of_decision_boundary(self):
        strong = self.adapter.evaluate(self.request(self.positive))
        weak = self.adapter.evaluate(self.request(self.negative))
        self.assertEqual(strong.output["tier"], "strong")
        self.assertEqual(weak.output["tier"], "weak")
        self.assertGreater(strong.output["router_probability"], weak.output["router_probability"])
        self.assertEqual(strong.metadata["native_router_operation"], "gateway.router.RouterGate.decide")
        self.assertEqual(strong.metadata["upstream_commit"], "0e1bf796e1d9599d33776d5ae5d9f91931df5c88")

    def test_native_verifier_and_cascade_gate_execute_with_real_weights(self):
        answer = np.zeros_like(self.negative)
        # First obtain the real verifier score, then exercise the native tau
        # boundary exactly at that score (accepted) and just above it (escalated).
        base = self.adapter.evaluate(self.request(self.negative, "cascade", answer, tau=0.0))
        score = base.output["verifier_score"]
        self.assertIsNotNone(score)
        accepted = self.adapter.evaluate(self.request(self.negative, "cascade", answer, tau=score))
        rejected = self.adapter.evaluate(self.request(self.negative, "cascade", answer, tau=min(1.0, score + 1e-5)))
        self.assertFalse(accepted.output["escalated"])
        self.assertEqual(accepted.output["tier"], "weak")
        self.assertTrue(rejected.output["escalated"])
        self.assertEqual(rejected.output["tier"], "strong")
        self.assertEqual(
            rejected.metadata["native_verifier_operation"],
            "routing.verifier.VerifierParams.score",
        )


if __name__ == "__main__":
    unittest.main()
