import json
import subprocess
import sys
import unittest
from pathlib import Path


class VerifierGatedExperimentTests(unittest.TestCase):
    def test_synthetic_comparison_reports_all_three_policies(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [sys.executable, str(root / "experiments" / "verifier_gated_synthetic.py")],
            cwd=root,
            check=True,
            capture_output=True,
            text=True,
        )
        report = json.loads(completed.stdout)
        self.assertEqual(report["evidence_scope"], "synthetic_development_fixtures_only")
        self.assertEqual(report["cases"], 4)
        self.assertEqual(
            set(report["policies"]),
            {"specialist_only", "harness_only", "verifier_gated_cascade"},
        )
        for metrics in report["policies"].values():
            self.assertIn("task_quality_exact_match", metrics)
            self.assertIn("escalation_rate", metrics)
            self.assertIn("mean_latency_ms", metrics)
            self.assertIn("mean_estimated_cost", metrics)


if __name__ == "__main__":
    unittest.main()
