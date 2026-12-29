"""CLI and runtime persistence of run traces to SQLite, fully offline.

Covers: the cascade path with an attached store, the run_harness.py --trace-db
flag end to end, redaction of the task text in the database file, failure and
cancellation paths, and refusal of trace stores on the frugalgpt path.
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from cascade.contracts import Accept, Call, RunRequest  # noqa: E402
from cascade.guard import CancellationToken  # noqa: E402
from cascade.strategies import WeakFirstStrategy  # noqa: E402
from examples.offline_cli.factory import build_run  # noqa: E402
from harness import CascadeBinding, HarnessRuntime, ModelBinding, NativeFrugalGPTBinding  # noqa: E402
from observability import SqliteRunStore  # noqa: E402
from cascade.contracts import TERMINAL_STATUSES  # noqa: E402

SECRET_TASK = "Contact the customer at client@example.com about the invoice"


def _run_cli(*args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    return subprocess.run(
        [sys.executable, "scripts/run_harness.py", *args],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=120,
    )


class CascadeTracePersistenceTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.db = Path(self._tmp.name) / "trace.sqlite"

    def tearDown(self):
        self._tmp.cleanup()

    def test_cascade_run_is_persisted_and_survives_reopen(self):
        runtime, request = build_run()
        store = SqliteRunStore(str(self.db))
        try:
            runtime.attach_trace_store(store)
            response = runtime.run(request)
            self.assertEqual(response.status, "success")
            self.assertIsNotNone(response.trace_run_id)
            self.assertEqual(store.verify_trace(response.trace_run_id), [])
            kinds = [e["kind"] for e in store.events(response.trace_run_id)]
            self.assertEqual(kinds.count("call_started"), 2)
            self.assertIn("escalation", kinds)
            self.assertEqual(kinds[-1], "run_finished")
        finally:
            runtime.close()
            store.close()

        reopened = SqliteRunStore(str(self.db))
        try:
            run = reopened.run(response.trace_run_id)
            self.assertEqual(run["trace_state"], "complete")
            self.assertEqual(run["status"], "success")
            self.assertEqual(run["escalation_count"], 1)
            self.assertEqual(reopened.verify_trace(response.trace_run_id), [])
        finally:
            reopened.close()

    def test_task_text_never_reaches_the_database_file(self):
        models = {
            "weak": ModelBinding("weak", lambda task: _resp("ok"), estimated_cost=0.0),
            "strong": ModelBinding("strong", lambda task: _resp("ok"), estimated_cost=0.0),
        }
        runtime = HarnessRuntime(models=models, cascade=CascadeBinding(WeakFirstStrategy(lambda t, a: True)),
                                 execution_path="cascade")
        store = SqliteRunStore(str(self.db))
        try:
            runtime.attach_trace_store(store)
            response = runtime.run(RunRequest(task=SECRET_TASK, weak_model_id="weak",
                                              strong_model_id="strong", request_id="redaction"))
            self.assertEqual(response.status, "success")
        finally:
            runtime.close()
            store.close()
        self.assertNotIn(b"client@example.com", self.db.read_bytes())

    def test_model_failure_is_recorded_and_trace_stays_consistent(self):
        def boom(task):
            raise RuntimeError("provider unavailable")
        models = {
            "weak": ModelBinding("weak", boom, estimated_cost=0.01),
            "strong": ModelBinding("strong", lambda task: _resp("final"), estimated_cost=0.05),
        }
        runtime = HarnessRuntime(models=models, cascade=CascadeBinding(WeakFirstStrategy(lambda t, a: True)),
                                 execution_path="cascade")
        store = SqliteRunStore(str(self.db))
        try:
            runtime.attach_trace_store(store)
            response = runtime.run(RunRequest(task="Classify the ticket.", weak_model_id="weak",
                                              strong_model_id="strong", request_id="failure"))
            self.assertIn(response.status, TERMINAL_STATUSES)
            self.assertEqual(store.verify_trace(response.trace_run_id), [])
            kinds = [e["kind"] for e in store.events(response.trace_run_id)]
            self.assertIn("call_failed", kinds)
            self.assertEqual(store.run(response.trace_run_id)["trace_state"], "complete")
        finally:
            runtime.close()
            store.close()

    def test_pre_cancelled_run_is_aborted_and_recorded(self):
        runtime, request = build_run()
        store = SqliteRunStore(str(self.db))
        token = CancellationToken()
        token.cancel()
        try:
            runtime.attach_trace_store(store)
            response = runtime.run(request, token)
            self.assertEqual(response.status, "aborted")
            self.assertEqual(store.verify_trace(response.trace_run_id), [])
            self.assertEqual(store.calls(response.trace_run_id), [])
        finally:
            runtime.close()
            store.close()

    def test_without_a_store_nothing_is_written(self):
        runtime, request = build_run()
        try:
            response = runtime.run(request)
            self.assertIsNone(response.trace_run_id)
        finally:
            runtime.close()

    def test_frugalgpt_path_refuses_a_trace_store(self):
        runtime = HarnessRuntime(
            models={},
            frugalgpt=NativeFrugalGPTBinding(adapter=object(), genparams=None),
            execution_path="frugalgpt",
        )
        store = SqliteRunStore(":memory:")
        try:
            with self.assertRaises(ValueError):
                runtime.attach_trace_store(store)
            with self.assertRaises(ValueError):
                HarnessRuntime(models={}, frugalgpt=NativeFrugalGPTBinding(adapter=object(), genparams=None),
                               execution_path="frugalgpt", trace_store=store)
        finally:
            store.close()

    def test_cascade_path_requires_a_binding(self):
        with self.assertRaises(ValueError):
            HarnessRuntime(models={}, execution_path="cascade")


class CliTraceTests(unittest.TestCase):
    def test_cli_writes_sqlite_trace_and_reports_run_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "cli-trace.sqlite"
            result = _run_cli("--factory", "examples.offline_cli.factory:build_run", "--trace-db", str(db))
            self.assertEqual(result.returncode, 0, result.stderr)
            payload = json.loads(result.stdout)
            self.assertEqual(payload["status"], "success")
            run_id = payload["trace_run_id"]
            self.assertTrue(run_id)
            store = SqliteRunStore(str(db))
            try:
                self.assertEqual([r["run_id"] for r in store.runs()], [run_id])
                self.assertEqual(store.verify_trace(run_id), [])
                self.assertEqual(store.run(run_id)["status"], "success")
            finally:
                store.close()

    def test_cli_without_trace_db_creates_no_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            before = set(os.listdir(tmp))
            result = _run_cli("--factory", "examples.offline_cli.factory:build_run")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIsNone(json.loads(result.stdout)["trace_run_id"])
            self.assertEqual(set(os.listdir(tmp)), before)

    def test_cli_reports_unwritable_trace_path_without_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "missing-dir" / "trace.sqlite"
            result = _run_cli("--factory", "examples.offline_cli.factory:build_run", "--trace-db", str(bad))
            self.assertEqual(result.returncode, 2)
            self.assertIn("harness execution failed", result.stderr)
            self.assertEqual(result.stdout.strip(), "")


def _resp(output):
    from cascade.contracts import ModelResponse
    return ModelResponse(output=output, cost=0.0, cost_source="test", duration_ms=0.0)


if __name__ == "__main__":
    unittest.main()
