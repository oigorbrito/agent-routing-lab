"""Static safety checks for the Phase 2 train-only entry point."""
import ast
from pathlib import Path
import unittest


class Phase2TrainOnlyScriptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_train_only.py"
        cls.source = cls.path.read_text(encoding="utf-8")
        cls.tree = ast.parse(cls.source, filename=str(cls.path))

    def test_script_is_valid_python_and_has_no_test_partition_argument(self):
        self.assertIsNotNone(self.tree)
        self.assertIn('"--train-rows"', self.source)
        self.assertIn('"--validation-rows"', self.source)
        self.assertIn('"--embed-model-manifest"', self.source)
        self.assertIn("validate_embedding_snapshot(", self.source)
        self.assertNotIn('"--test-rows"', self.source)
        self.assertNotIn("test_manifest", self.source)
        self.assertNotIn("test_idx", self.source)

    def test_uses_native_lower_level_lre_training_functions(self):
        self.assertIn("train_mf(", self.source)
        self.assertIn("train_verifier_head(", self.source)
        self.assertNotIn("scripts/train_router.py", self.source)
        self.assertNotIn("scripts/train_verifier.py", self.source)

    def test_frugalgpt_training_is_native_and_only_predicts_validation_rows(self):
        self.assertIn("train_native_frugalgpt_scorer(", self.source)
        training_adapter = (
            Path(__file__).resolve().parents[1] / "benchmark" / "frugalgpt_training.py"
        ).read_text(encoding="utf-8")
        self.assertIn("score.train(train_texts, labels)", training_adapter)
        self.assertNotIn("scorer.train(train_texts, train_labels)", self.source)
        self.assertIn('"--frugalgpt-epochs"', self.source)
        self.assertIn('"--frugalgpt-batch-size"', self.source)
        self.assertIn('"--frugalgpt-max-length"', self.source)
        self.assertIn("val_texts, torch, max_length=args.frugalgpt_max_length", self.source)
        self.assertNotIn("all_texts", self.source)
        self.assertIn("calibrate_native_frugalgpt_policy(", self.source)
        self.assertIn("frugalgpt_validation_metrics(", self.source)
        self.assertIn("brier_skill_vs_prevalence", self.source)

    def test_input_validation_happens_before_any_training_imports(self):
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        source = ast.get_source_segment(self.source, main)
        self.assertLess(source.index("validate_training_inputs("), source.index("train_mf("))
        self.assertIn('"held_out_test_access": False', self.source)


if __name__ == "__main__":
    unittest.main()
