"""Static checks for the retired combined runner."""
import ast
from pathlib import Path
import unittest


class PersonalBenchmarkScriptTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(__file__).resolve().parents[1] / "experiments" / "routerbench_personal_compare.py"
        self.source = self.path.read_text(encoding="utf-8")
        self.tree = ast.parse(self.source, filename=str(self.path))

    def test_legacy_runner_is_valid_python_without_importing_training_dependencies(self):
        self.assertIsNotNone(self.tree)

    def test_runner_pins_historical_upstream_revisions_for_audit(self):
        self.assertIn("ROUTERBENCH_SHA256", self.source)
        self.assertIn("FRUGAL_COMMIT", self.source)
        self.assertIn("LRE_COMMIT", self.source)

    def test_main_fails_closed_before_parsing_arguments_or_loading_data(self):
        main = next(node for node in self.tree.body if isinstance(node, ast.FunctionDef) and node.name == "main")
        calls = [node.func.id for node in ast.walk(main)
                 if isinstance(node, ast.Call) and isinstance(node.func, ast.Name)]
        self.assertIn("print", calls)
        self.assertNotIn("parse_args", calls)
        main_source = ast.get_source_segment(self.source, main)
        self.assertNotIn("subprocess", main_source)
        self.assertIn("REFUSED:", self.source)


if __name__ == "__main__":
    unittest.main()
