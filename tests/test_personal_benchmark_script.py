"""Static checks for the opt-in personal benchmark runner."""
import ast
from pathlib import Path
import unittest


class PersonalBenchmarkScriptTests(unittest.TestCase):
    def test_runner_is_valid_python_without_importing_training_dependencies(self):
        path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_personal_compare.py"
        source = path.read_text(encoding="utf-8")
        ast.parse(source, filename=str(path))

    def test_runner_pins_data_and_upstream_revisions(self):
        path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_personal_compare.py"
        source = path.read_text(encoding="utf-8")
        self.assertIn("ROUTERBENCH_SHA256", source)
        self.assertIn("FRUGAL_COMMIT", source)
        self.assertIn("LRE_COMMIT", source)
        self.assertIn("verify_commit", source)
        self.assertNotIn("from FrugalGPT import", source)

    def test_runner_validates_model_pair_before_expensive_training(self):
        path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_personal_compare.py"
        source = path.read_text(encoding="utf-8")
        self.assertLess(source.index("resolve_preflight"), source.index('str(lre_root / "scripts" / "train_router.py")'))
        self.assertIn("preflight_ds = build_dataset", source)
        self.assertIn("args.weak = resolve_preflight", source)

    def test_runner_reserves_test_split_for_reporting(self):
        path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_personal_compare.py"
        source = path.read_text(encoding="utf-8")
        self.assertIn('"test_touched_for_calibration": False', source)
        self.assertIn("train_idx", source)
        self.assertIn("val_idx", source)
        self.assertIn("test_idx", source)
        self.assertIn("split metadata", source)
        self.assertIn("expected_pair", source)
        self.assertIn("actual_pair", source)


if __name__ == "__main__":
    unittest.main()
