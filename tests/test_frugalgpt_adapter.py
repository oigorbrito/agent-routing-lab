import sys
import types
import unittest
from unittest.mock import patch

from adapter_lab.contract import EvaluationRequest
from adapters.frugalgpt.llmchain import FrugalGPTLLMChainAdapter


class FakeLLMChain:
    def __init__(self, metric, L_max):
        self.metric = metric
        self.L_max = L_max

    def predict(self, responses, scores):
        return {
            "answer": {"q1": responses[self.model_ids[0]]["answer"]["q1"]},
            "cost": {"q1": 0.01},
            "query_apis": {"q1": self.model_ids[:1]},
        }


class FrugalGPTAdapterTests(unittest.TestCase):
    def request(self):
        return EvaluationRequest(
            input={
                "responses": {
                    "cheap": {"answer": {"q1": "cached answer"}, "cost": {"q1": 0.01}},
                    "strong": {"answer": {"q1": "better cached answer"}, "cost": {"q1": 0.10}},
                },
                "scores": {"cheap": {"q1": 0.9}, "strong": {"q1": 0.99}},
            },
            options={"model_ids": ["cheap", "strong"], "thresholds": [0.2, 1.0]},
            request_id="frugal-1",
        )

    def test_calls_native_llmchain_predict_and_reports_scope(self):
        fake_module = types.ModuleType("FrugalGPT.llmchain")
        fake_module.LLMChain = FakeLLMChain
        fake_package = types.ModuleType("FrugalGPT")
        fake_package.__path__ = []
        with patch.dict(sys.modules, {"FrugalGPT": fake_package, "FrugalGPT.llmchain": fake_module}):
            result = FrugalGPTLLMChainAdapter().evaluate(self.request())
        self.assertEqual(result.output["answer"]["q1"], "cached answer")
        self.assertEqual(result.output["query_apis"]["q1"], ["cheap"])
        self.assertEqual(result.metadata["upstream_operation"], "LLMChain.predict")
        self.assertEqual(result.metadata["strategy_source"], "request.options")

    def test_rejects_missing_model_data(self):
        request = EvaluationRequest(
            input={"responses": {}, "scores": {}},
            options={"model_ids": ["cheap"], "thresholds": [1.0]},
        )
        with self.assertRaises(ValueError):
            FrugalGPTLLMChainAdapter().evaluate(request)

    def test_rejects_threshold_count_mismatch(self):
        request = EvaluationRequest(
            input={"responses": {"cheap": {}}, "scores": {"cheap": {}}},
            options={"model_ids": ["cheap"], "thresholds": []},
        )
        with self.assertRaises(ValueError):
            FrugalGPTLLMChainAdapter().evaluate(request)


if __name__ == "__main__":
    unittest.main()
