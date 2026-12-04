import pickle
from pathlib import Path
import unittest
import numpy as np

from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR
from benchmark.frugalgpt_training import (
    FrugalGPTCalibrationError,
    build_optimizer_matrices,
    calibrate_native_frugalgpt_policy,
    frugalgpt_binary_score_labels,
    native_score_training_config,
    train_native_frugalgpt_scorer,
    frugalgpt_validation_metrics,
)


class _PickleableFakeTrainingArguments:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class FrugalGPTTrainingAdapterTests(unittest.TestCase):
    def setUp(self):
        self.model_ids = tuple(EXPECTED_MODEL_PAIR.values())
        weak, strong = self.model_ids
        self.quality = {weak: [0.2, 0.4, 0.8], strong: [0.9, 0.7, 1.0]}
        self.cost = {weak: [0.001, 0.001, 0.001], strong: [0.02, 0.02, 0.02]}
        self.scores = {weak: [0.3, 0.4, 0.8], strong: [0.8, 0.7, 0.9]}

    def test_score_labels_match_native_binary_classifier(self):
        self.assertEqual(frugalgpt_binary_score_labels([0.49, 0.5, 0.9]), [0, 1, 1])

    def test_builds_quality_cumulative_cost_and_score_distance_matrices(self):
        quality, cost, distance = build_optimizer_matrices(
            self.model_ids, self.quality, self.cost, self.scores
        )
        np.testing.assert_allclose(quality[:, 0], self.quality[self.model_ids[0]])
        np.testing.assert_allclose(cost[:, 1], [0.021, 0.021, 0.021])
        np.testing.assert_allclose(distance[:, 0], [0.7, 0.6, 0.2])

    def test_calibration_uses_only_frozen_weak_to_strong_order(self):
        seen = []
        def fake_optimizer(quality, cumulative_cost, distance, budget):
            seen.append((quality.copy(), cumulative_cost.copy(), distance.copy(), budget))
            return float(quality.mean()), [0.5, 1.0], [0.5]
        result = calibrate_native_frugalgpt_policy(
            model_ids=self.model_ids,
            quality_by_model=self.quality,
            cost_by_model=self.cost,
            scores_by_model=self.scores,
            budget=0.05,
            optimizer=fake_optimizer,
        )
        self.assertEqual(len(seen), 1)
        # The validator freezes weak-to-strong order because order changes
        # FrugalGPT's fallback semantics; calibration must never emit reverse order.
        self.assertEqual(result["model_ids"], list(self.model_ids))
        self.assertAlmostEqual(result["expected_cost"], 0.014333333333333334)
        self.assertEqual(result["budget"], 0.05)

    def test_calibration_rejects_reverse_or_noncanonical_model_order(self):
        optimizer_calls = []

        def fake_optimizer(*args):
            optimizer_calls.append(args)
            return 0.8, [0.5, 1.0], [0.5]

        invalid_orders = (
            list(reversed(self.model_ids)),
            ["unknown-weak-model", "unknown-strong-model"],
            [self.model_ids[0]],
            [self.model_ids[0], self.model_ids[0]],
        )
        for model_ids in invalid_orders:
            with self.subTest(model_ids=model_ids):
                with self.assertRaisesRegex(FrugalGPTCalibrationError, "frozen weak-to-strong"):
                    calibrate_native_frugalgpt_policy(
                        model_ids=model_ids,
                        quality_by_model=self.quality,
                        cost_by_model=self.cost,
                        scores_by_model=self.scores,
                        budget=0.05,
                        optimizer=fake_optimizer,
                    )
        self.assertEqual(optimizer_calls, [])

    def test_bounded_native_scorer_profile_is_explicit_and_reproducible(self):
        config = native_score_training_config()
        self.assertEqual(config["architecture"], "distilbert-base-uncased")
        self.assertEqual(config["epochs"], 1)
        self.assertEqual(config["per_device_train_batch_size"], 32)
        self.assertEqual(config["max_length"], 128)
        self.assertEqual(config["seed"], 2024)
        self.assertEqual(config["native_internal_validation_fraction"], 0.2)

    def test_bounded_native_scorer_profile_rejects_invalid_limits(self):
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "max_length"):
            native_score_training_config(max_length=513)
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "epochs"):
            native_score_training_config(epochs=0)

    def _run_native_training_wrapper(self, *, fail=False, test_size=0.2):
        import sys
        import types
        from unittest.mock import patch

        captured = {}
        validation_fraction = test_size

        class FakeTokenizer:
            model_max_length = 512

            def __call__(self, *args, **kwargs):
                return {"max_length": kwargs.get("max_length")}

        original_tokenizer = FakeTokenizer()

        scoring = types.ModuleType("FrugalGPT.scoring")
        scoring.TrainingArguments = _PickleableFakeTrainingArguments
        transformers = types.ModuleType("transformers")
        transformers.set_seed = lambda seed: captured.setdefault("seed", seed)

        class FakeTrainerState:
            log_history = [{
                "train_runtime": 12.0,
                "train_steps_per_second": 2.0,
                "train_loss": 0.25,
            }]
            global_step = 24
            epoch = 1.0

        class FakeTrainer:
            state = FakeTrainerState()

            def evaluate(self):
                return {"eval_accuracy": 0.75}

        class FakeScore:
            score_type = "DistilBert"
            test_size = validation_fraction
            tokenizer = original_tokenizer

            def train(self, texts, labels):
                captured["texts"] = list(texts)
                captured["labels"] = list(labels)
                captured["patched_training_arguments"] = scoring.TrainingArguments
                captured["training_arguments_instance"] = scoring.TrainingArguments(
                    output_dir="ignored",
                    num_train_epochs=99,
                    per_device_train_batch_size=1,
                    per_device_eval_batch_size=64,
                    warmup_steps=500,
                    weight_decay=0.01,
                    logging_dir="ignored-logs",
                    logging_steps=10,
                    evaluation_strategy="epoch",
                    save_strategy="epoch",
                    load_best_model_at_end=True,
                    seed=2024,
                )
                captured["training_arguments"] = captured["training_arguments_instance"].kwargs
                encoded = self.tokenizer(
                    ["one"], truncation=True, padding=True, max_length=512
                )
                captured["encoded_max_length"] = encoded["max_length"]
                self.trainer = FakeTrainer()
                if fail:
                    raise RuntimeError("simulated native Trainer failure")
                return "native-model"

        score = FakeScore()
        original_arguments = scoring.TrainingArguments
        with patch.dict(sys.modules, {
            "FrugalGPT.scoring": scoring,
            "transformers": transformers,
        }):
            if fail:
                with self.assertRaisesRegex(RuntimeError, "simulated native Trainer failure"):
                    train_native_frugalgpt_scorer(
                        score, ["a"] * 10, [0, 1] * 5,
                        output_dir="/tmp/frugalgpt-test",
                    )
            else:
                model, metrics = train_native_frugalgpt_scorer(
                    score, ["a"] * 10, [0, 1] * 5,
                    output_dir="/tmp/frugalgpt-test",
                )

        self.assertIs(scoring.TrainingArguments, original_arguments)
        self.assertIs(score.tokenizer, original_tokenizer)
        self.assertIsNot(captured["patched_training_arguments"], original_arguments)
        self.assertIs(type(captured["training_arguments_instance"]), original_arguments)
        restored = pickle.loads(pickle.dumps(captured["training_arguments_instance"]))
        self.assertEqual(restored.kwargs, captured["training_arguments"])
        self.assertEqual(captured["seed"], 2024)
        self.assertEqual(captured["encoded_max_length"], 128)
        args = captured["training_arguments"]
        self.assertEqual(args["num_train_epochs"], 1)
        self.assertEqual(args["per_device_train_batch_size"], 32)
        self.assertEqual(args["per_device_eval_batch_size"], 64)
        self.assertEqual(args["warmup_steps"], 1)
        self.assertEqual(args["warmup_ratio"], 0.0)
        self.assertEqual(args["weight_decay"], 0.01)
        self.assertEqual(args["save_total_limit"], 2)
        self.assertEqual(args["report_to"], [])
        self.assertEqual(args["logging_steps"], 100)
        self.assertEqual(args["fp16"], False)
        self.assertEqual(args["dataloader_num_workers"], 0)
        # Compare with the platform-native form the adapter records (str(Path(...))).
        self.assertEqual(args["output_dir"], str(Path("/tmp/frugalgpt-test")))
        self.assertEqual(captured["texts"], ["a"] * 10)
        self.assertEqual(captured["labels"], [0, 1] * 5)
        if not fail:
            self.assertEqual(model, "native-model")
            self.assertEqual(metrics["training"]["train_runtime"], 12.0)
            self.assertEqual(metrics["training"]["train_loss"], 0.25)
            self.assertEqual(metrics["internal_validation"]["eval_accuracy"], 0.75)

    def test_native_score_training_wrapper_applies_profile_and_restores_on_success(self):
        self._run_native_training_wrapper()

    def test_native_score_training_wrapper_restores_on_training_exception(self):
        self._run_native_training_wrapper(fail=True)

    def test_native_score_training_wrapper_rejects_unrecorded_internal_split(self):
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "Score.test_size"):
            self._run_native_training_wrapper(test_size=0.55)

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
        broken = {self.model_ids[0]: [0.1], self.model_ids[1]: [0.2, 0.3]}
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "same non-zero length"):
            build_optimizer_matrices(self.model_ids, broken, self.cost, self.scores)

    def test_rejects_invalid_quality(self):
        broken = {self.model_ids[0]: [1.2], self.model_ids[1]: [0.3]}
        with self.assertRaisesRegex(FrugalGPTCalibrationError, "in \\[0,1\\]"):
            build_optimizer_matrices(self.model_ids, broken, self.cost, self.scores)


if __name__ == "__main__":
    unittest.main()
