import unittest

from adapter_lab.contract import EvaluationRequest
from adapters.llm_routing_engine import LLMRoutingEngineAdapter


class LLMRoutingEngineAdapterTests(unittest.TestCase):
    def test_manifest_pins_upstream_and_declares_narrow_capabilities(self):
        manifest = LLMRoutingEngineAdapter().manifest
        self.assertEqual(manifest.project, "mangnit/llm-routing-engine")
        self.assertEqual(manifest.version, "0e1bf796e1d9599d33776d5ae5d9f91931df5c88")
        self.assertIn("predictive-router", manifest.capabilities)
        self.assertIn("cascade-verifier", manifest.capabilities)

    def test_rejects_unknown_operation(self):
        request = EvaluationRequest(
            input={"query_embedding": [0.1, 0.2]},
            options={"operation": "generate"},
        )
        with self.assertRaisesRegex(ValueError, "operation"):
            LLMRoutingEngineAdapter().evaluate(request)

    def test_rejects_non_finite_embedding(self):
        request = EvaluationRequest(
            input={"query_embedding": [0.1, float("nan")]},
            options={"router_artifact_dir": "unused"},
        )
        with self.assertRaisesRegex(ValueError, "finite"):
            LLMRoutingEngineAdapter().evaluate(request)

    def test_requires_router_artifacts(self):
        request = EvaluationRequest(input={"query_embedding": [0.1, 0.2]})
        with self.assertRaisesRegex(ValueError, "router_artifact_dir"):
            LLMRoutingEngineAdapter().evaluate(request)


if __name__ == "__main__":
    unittest.main()
