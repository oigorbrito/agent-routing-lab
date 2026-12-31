import tempfile
import unittest
from pathlib import Path

from FrugalGPT import optimizer
from FrugalGPT.llmchain import LLMChain

from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR
from benchmark.frugalgpt_training import (
    calibrate_native_frugalgpt_policy,
    configure_native_llmchain,
)


class FrugalGPTRouterBenchNativeCalibrationTests(unittest.TestCase):
    def test_native_optimizer_and_llmchain_predict_round_trip(self):
        weak, strong = EXPECTED_MODEL_PAIR.values()
        model_ids = [weak, strong]
        quality = {
            weak: [0.2, 0.4, 0.8, 0.5],
            strong: [0.9, 0.7, 1.0, 0.8],
        }
        costs = {
            weak: [0.001, 0.001, 0.001, 0.001],
            strong: [0.02, 0.02, 0.02, 0.02],
        }
        predicted_scores = {
            weak: [0.3, 0.4, 0.8, 0.5],
            strong: [0.8, 0.7, 0.9, 0.8],
        }
        policy = calibrate_native_frugalgpt_policy(
            model_ids=model_ids,
            quality_by_model=quality,
            cost_by_model=costs,
            scores_by_model=predicted_scores,
            budget=0.05,
            optimizer=optimizer.optimize,
        )
        self.assertEqual(set(policy["model_ids"]), set(model_ids))
        self.assertEqual(len(policy["thresholds"]), 2)

        query_ids = ["q1", "q2", "q3", "q4"]
        responses = {
            weak: {
                "answer": dict(zip(query_ids, ["w1", "w2", "w3", "w4"], strict=True)),
                "cost": dict(zip(query_ids, costs[weak], strict=True)),
            },
            strong: {
                "answer": dict(zip(query_ids, ["s1", "s2", "s3", "s4"], strict=True)),
                "cost": dict(zip(query_ids, costs[strong], strict=True)),
            },
        }
        scores = {
            model: dict(zip(query_ids, predicted_scores[model], strict=True))
            for model in model_ids
        }
        with tempfile.TemporaryDirectory() as tmp:
            strategy_path = str(Path(tmp) / "strategy.json")
            chain = LLMChain(metric="em", L_max=2, strategy_path=strategy_path)
            configure_native_llmchain(chain, policy, strategy_path)
            loaded = LLMChain(metric="em", L_max=2, strategy_path=strategy_path)
            loaded.setbudget(policy["budget"])
            self.assertTrue(loaded.loadstrategy(strategy_path))
            result = loaded.predict(responses, scores)
        self.assertEqual(set(result["answer"]), set(query_ids))
        self.assertEqual(set(result["cost"]), set(query_ids))
        self.assertTrue(all(cost >= 0 for cost in result["cost"].values()))


if __name__ == "__main__":
    unittest.main()
