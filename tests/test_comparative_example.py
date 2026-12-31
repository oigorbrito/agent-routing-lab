"""The committed synthetic example must regenerate byte for byte from its fixtures."""
import tempfile
import unittest
from pathlib import Path

from benchmark.comparative import evaluate, write_reports
from tests.test_comparative_evaluator import fixture_inputs

EXAMPLE = Path(__file__).resolve().parents[1] / "examples" / "comparative"


class ComparativeExampleTests(unittest.TestCase):
    def test_regenerated_example_matches_committed_files(self):
        records, config, provenance = fixture_inputs()
        report = evaluate(records, config, provenance)
        with tempfile.TemporaryDirectory() as tmp:
            write_reports(report, tmp)
            for name in ("report.json", "policies.csv", "decisions.csv"):
                with self.subTest(name):
                    self.assertEqual((Path(tmp) / name).read_bytes(), (EXAMPLE / name).read_bytes())

    def test_example_is_declared_synthetic(self):
        text = (EXAMPLE / "report.json").read_text(encoding="utf-8")
        self.assertIn('"split": "synthetic"', text)
        self.assertIn("Oracle is an upper bound", text)


if __name__ == "__main__":
    unittest.main()
