"""Live smoke test against the pinned FrugalGPT source, without provider APIs."""
import unittest

from adapter_lab.contract import EvaluationRequest
from adapters.frugalgpt.llmchain import FRUGALGPT_COMMIT, FrugalGPTLLMChainAdapter


class FrugalGPTLiveTests(unittest.TestCase):
    def test_native_llmchain_predict_selects_from_cached_outputs(self):
        request = EvaluationRequest(
            input={
                "responses": {
                    "cheap": {
                        "answer": {"q1": "cached cheap answer"},
                        "cost": {"q1": 0.001},
                        "quality": {"q1": 1.0},
                    },
                    "strong": {
                        "answer": {"q1": "cached strong answer"},
                        "cost": {"q1": 0.02},
                        "quality": {"q1": 1.0},
                    },
                },
                "scores": {
                    "cheap": {"q1": 0.99},
                    "strong": {"q1": 0.95},
                },
            },
            options={
                "model_ids": ["cheap", "strong"],
                "thresholds": [0.5, 1.0],
                "metric": "em",
            },
            request_id="frugalgpt-live-1",
        )

        result = FrugalGPTLLMChainAdapter().evaluate(request)

        self.assertEqual(result.output["answer"]["q1"], "cached cheap answer")
        self.assertEqual(result.output["cost"]["q1"], 0.001)
        self.assertEqual(result.output["query_apis"]["q1"], ["cheap"])
        self.assertEqual(result.metadata["upstream_commit"], FRUGALGPT_COMMIT)
        self.assertGreaterEqual(result.duration_ms, 0)


if __name__ == "__main__":
    unittest.main()
