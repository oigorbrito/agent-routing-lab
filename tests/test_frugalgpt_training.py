import unittest
import numpy as np

from benchmark.frugalgpt_training import (
    FrugalGPTCalibrationError,
    build_optimizer_matrices,
    calibrate_native_frugalgpt_policy,
    frugalgpt_binary_score_labels,
    native_score_training_config,
    frugalgpt_validation_metrics,
)


class FrugalGPTTrainingAdapterTests(unittest.TestCase):
    def setUp(self):
        self.quality = {"weak": [0.2, 0.4, 0.8], "strong": [0.9, 0.7, 1.0]}
        self.cost = {"weak": [0.001, 0.001, 0.001], "strong": [0.02, 0.02, 0.02]}
        self.scores = {"weak": [0.3, 0.4, 0.8], "strong": [0.8, 0.7, 0.9]}

    def test_score_labels_match_native_binary_classifier(self):
        self.assertEqual(frugalgpt_binary_score_labels([0.49, 0.5, 0.9]), [0, 1, 1])

    def test_builds_quality_cumulative_cost_and_score_distance_matrices(self):
        quality, cost, distance = build_optimizer_matrices(
            ["weak", "strong"], self.quality, self.cost, self.scores
        )
        np.testing.assert_allclose(quality[:, 0], self.quality["weak"])
        np.testing.assert_allclose(cost[:, 1], [0.021, 0.021, 0.021])
        np.testing.assert_allclose(distance[:, 0], [0.7, 0.6, 0.2])

    def test_calibration_calls_native_optimizer_for_both_orders(self):
        seen = []
        def fake_optimizer(quality, cumulative_cost, distance, budget):
            seen.append((quality.copy(), cumulative_cost.copy(), distance.copy(), budget))
            return float(quality.mean()), [0.5, 1.0], [0.5]
        result = calibrate_native_frugalgpt_policy(
            model_ids=["weak", "strong"],
            quality_by_model=self.quality,
            cost_by_model=self.cost,
            scores_by_model=self.scores,
            budget=0.05,
            optimizer=fake_optimizer,
        )
        self.assertEqual(len(seen), 2)
        # The fake optimizer ties on quality; the adapter then prefers the
        # lower expected-cost order. Weak-first costs less for this fixture.
        self.assertEqual(result["model_ids"], ["weak", "strong"])
        self.assertAlmostEqual(result["expected_cost"], 0.014333333333333334)
        self.assertEqual(result["budget"], 0.05)


    def test_bounded_native_scorer_profile_is_explicit_and_reproducible(self):
        config = native_score_training_config()
        self.assertEqual(config["architecture"], "distilbert-base-uncased")
        self.assertEqual(config["epochs"], 3)
        self.assertEqual(config["per_device_train_batch_size"], 32)
        self.assertEqual(config["max_length"], 256)
        self.assertEqual(config["seed"], 2024)
        self.assertEqual(config["native_internal_validation_fraction"], 0.2)

    def test_bounded_native_scorer_profile_rejects_invalid_limits(self):
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "max_length"):
            native_score_training_config(max_length=513)
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "epochs"):
            native_score_training_config(epochs=0)

    def test_validation_gate_requires_discrimination_and_brier_skill(self):
        result = frugalgpt_validation_metrics(
            [0, 0, 1, 1], [0.1, 0.3, 0.7, 0.9]
        )
        self.assertGreater(result["roc_auc"], 0.5)
        self.assertGreater(result["brier_skill_vs_prevalence"], 0.0)

    def test_validation_gate_rejects_single_class_validation(self):
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "both binary quality classes"):
            frugalgpt_validation_metrics([1, 1, 1], [0.8, 0.9, 0.7])

    def test_rejects_misaligned_vectors(self):
        broken = {"weak": [0.1], "strong": [0.2, 0.3]}
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "same non-zero length"):
            build_optimizer_matrices(["weak", "strong"], broken, self.cost, self.scores)

    def test_rejects_invalid_quality(self):
        broken = {"weak": [1.2], "strong": [0.3]}
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "in \[0,1\]"):
            build_optimizer_matrices(["weak", "strong"], broken, self.cost, self.scores)


if __name__ == "__main__":
    unittest.main()
