import os
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class RunHarnessEntrypointTests(unittest.TestCase):
    def test_script_imports_the_harness_package_even_when_run_directly(self):
        # Run as the operator does: no PYTHONPATH, script path, cwd at the repository root.
        env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
        result = subprocess.run(
            [sys.executable, "scripts/run_harness.py", "--factory", "deployment.operational_factory:build_run"],
            cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
        )
        self.assertNotIn("cannot import name", result.stderr)
        self.assertNotIn("ImportError", result.stderr)
        # Without the environment the factory refuses before any I/O: a clean, expected failure.
        self.assertEqual(result.returncode, 2)
        self.assertIn("ARL_OPERATIONAL_CONFIG", result.stderr)


if __name__ == "__main__":
    unittest.main()
