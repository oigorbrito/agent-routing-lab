"""End-to-end composition: the example, the smoke command with traces, and their refusals.

Everything runs against local simulators on 127.0.0.1. No provider, credential or cost is involved.
"""
import importlib.util
import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from simulation import smoke

ROOT = Path(__file__).resolve().parents[1]


def load_example():
    spec = importlib.util.spec_from_file_location("run_example", ROOT / "examples" / "end_to_end" / "run_example.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class EndToEndExampleTests(unittest.TestCase):
    def test_example_passes_every_expectation(self):
        example = load_example()
        with tempfile.TemporaryDirectory() as tmp:
            output = io.StringIO()
            with redirect_stdout(output):
                code = example.main(["--workdir", str(Path(tmp) / "e2e")])
        self.assertEqual(code, 0, output.getvalue())
        self.assertNotIn("[FAIL]", output.getvalue())
        self.assertIn("[PASS] memory recalled the fact written in session 1", output.getvalue())

    def test_example_refuses_a_workdir_that_already_holds_state(self):
        example = load_example()
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "e2e"
            workdir.mkdir()
            (workdir / "memory.sqlite").write_bytes(b"")
            with self.assertRaises(SystemExit):
                example.main(["--workdir", str(workdir)])


class SmokeTraceTests(unittest.TestCase):
    def test_smoke_persists_one_verified_trace_per_scenario_and_reports_metrics(self):
        import json
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "traces.sqlite"
            report = Path(tmp) / "report.json"
            output = io.StringIO()
            with redirect_stdout(output):
                code = smoke.main(["--trace-db", str(db), "--report", str(report)])
            data = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(code, 0, output.getvalue())
        self.assertEqual(data["trace_metrics"]["total_runs"], len(smoke.SCENARIOS))
        self.assertEqual(data["trace_metrics"]["by_status"].get("timeout"), 1)
        self.assertIn("integrity verified", output.getvalue())

    def test_smoke_refuses_to_append_to_an_existing_trace_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "traces.sqlite"
            db.write_bytes(b"")
            with self.assertRaises(SystemExit):
                smoke.main(["--trace-db", str(db), "--only", "malformed_json"])


if __name__ == "__main__":
    unittest.main()
