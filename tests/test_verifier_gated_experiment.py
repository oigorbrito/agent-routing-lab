import json
import subprocess
import sys
import unittest
from pathlib import Path


class VerifierGatedExperimentTests(unittest.TestCase):
    def test_synthetic_comparison_reports_all_three_policies(self):
        root = Path(__file__).resolve().parents[1]
        completed = subprocess.run(
            [sys.executable, "-m", "experiments.verifier_gated_synthetic"],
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

        # Expected values follow from the four fixtures: the specialist is right
        # only on sum-2-2, the harness is right on all four, and the cascade
        # escalates the three cases its verifier rejects or finds inconclusive.
        expected = {
            "specialist_only": (0.25, 0.0, 0.01),
            "harness_only": (1.0, 1.0, 0.10),
            "verifier_gated_cascade": (1.0, 0.75, 0.085),
        }
        for policy, (quality, escalation, cost) in expected.items():
            with self.subTest(policy=policy):
                metrics = report["policies"][policy]
                self.assertEqual(metrics["completed_runs"], 4)
                self.assertAlmostEqual(metrics["task_quality_exact_match"], quality)
                self.assertAlmostEqual(metrics["escalation_rate"], escalation)
                self.assertAlmostEqual(metrics["mean_estimated_cost"], cost)


if __name__ == "__main__":
    unittest.main()
