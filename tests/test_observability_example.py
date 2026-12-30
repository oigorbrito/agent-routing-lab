"""The shipped sample trace must be reproducible from the generator, byte for byte."""
import importlib.util
import io
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples" / "observability"


def load_generator():
    spec = importlib.util.spec_from_file_location("generate_sample", EXAMPLE / "generate_sample.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SampleReproducibilityTests(unittest.TestCase):
    def test_regenerated_trace_matches_committed_bytes(self):
        from observability import compute_metrics
        generator = load_generator()
        store = generator.build_store()
        self.addCleanup(store.close)
        buffer = io.StringIO()
        store.export_jsonl(buffer)
        committed = (EXAMPLE / "sample_trace.jsonl").read_text(encoding="utf-8")
        self.assertEqual(buffer.getvalue(), committed)
        metrics = json.dumps(compute_metrics(store), indent=2, sort_keys=True, default=str) + "\n"
        self.assertEqual(metrics, (EXAMPLE / "sample_metrics.json").read_text(encoding="utf-8"))

    def test_sample_contains_no_raw_secret_or_personal_data(self):
        text = (EXAMPLE / "sample_trace.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("EXAMPLE-NOT-A-REAL-KEY", text)
        self.assertNotIn("client@example.com", text)
        self.assertNotIn("Summarise the quarterly report", text)

    def test_every_sample_run_verifies(self):
        from observability import SqliteRunStore
        generator = load_generator()
        store = generator.build_store()
        self.addCleanup(store.close)
        for run in store.runs():
            with self.subTest(run["run_id"]):
                self.assertEqual(store.verify_trace(run["run_id"]), [])


if __name__ == "__main__":
    unittest.main()
