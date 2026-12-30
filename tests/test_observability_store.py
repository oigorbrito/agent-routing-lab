"""Persistence, recovery, integrity and export tests for the trace store."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path

from observability import SqliteRunStore, TraceStoreError


_OPEN_STORES = []


def _tracked(store):
    """Register a store so tearDownModule closes it (open SQLite handles leak and lock files)."""
    _OPEN_STORES.append(store)
    return store


def tearDownModule():
    while _OPEN_STORES:
        _OPEN_STORES.pop().close()


def fixed_clock():
    counter = iter(range(1, 10_000))
    return lambda: f"2026-01-01T00:00:{next(counter):05d}Z"


def new_store(path=":memory:"):
    return _tracked(SqliteRunStore(path, clock=fixed_clock()))


def begin(store, run_id="run-a"):
    store.begin_run(run_id, request_id="req", weak_model_id="w", strong_model_id="s",
                    task_sha256="0" * 64, task_chars=10)


def finish(store, run_id="run-a", status="completed"):
    store.finish_run(run_id, {
        "status": status, "reason": "done", "final_answer": "ans", "total_cost": None,
        "estimated_total_cost": 0.1, "elapsed_ms": 5.0, "attempted_calls": 0,
        "answered_calls": 0, "retry_count": 0, "escalation_count": 0,
        "input_tokens": None, "output_tokens": None,
    })


class StoreTests(unittest.TestCase):
    def test_events_are_contiguous_and_finalized_run_verifies(self):
        store = new_store()
        begin(store)
        store.append_event("run-a", "run_started", {"x": 1})
        store.append_event("run-a", "decision", {"action": "Call"})
        finish(store)
        self.assertEqual([e["seq"] for e in store.events("run-a")], [1, 2, 3])
        self.assertEqual(store.events("run-a")[-1]["kind"], "run_finished")
        self.assertEqual(store.verify_trace("run-a"), [])

    def test_appending_after_finalization_is_refused(self):
        store = new_store()
        begin(store)
        finish(store)
        with self.assertRaises(TraceStoreError):
            store.append_event("run-a", "late", {})

    def test_unknown_run_is_refused(self):
        store = new_store()
        with self.assertRaises(TraceStoreError):
            store.append_event("missing", "x", {})

    def test_secrets_in_payloads_are_redacted_before_storage(self):
        store = new_store()
        begin(store)
        store.append_event("run-a", "decision", {"reason": "use api_key=HIDDENVALUE123 now"})
        stored = store.events("run-a")[0]["payload"]["reason"]
        self.assertNotIn("HIDDENVALUE123", stored)

    def test_unsupported_schema_version_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "t.sqlite"
            store = SqliteRunStore(path)
            store._conn.execute("UPDATE schema_info SET version = 99")
            store._conn.commit()
            store.close()
            with self.assertRaises(TraceStoreError):
                SqliteRunStore(path)


class RecoveryTests(unittest.TestCase):
    def test_partial_trace_survives_restart_and_is_visible_as_open(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.sqlite"
            store = SqliteRunStore(path, clock=fixed_clock())
            begin(store)
            store.append_event("run-a", "decision", {"action": "Call"})
            store.close()  # simulated crash: no finalization
            reopened = SqliteRunStore(path, clock=fixed_clock())
            self.assertEqual(reopened.run("run-a")["trace_state"], "open")
            self.assertEqual([e["kind"] for e in reopened.events("run-a")], ["decision"])
            reopened.close()

    def test_explicit_recovery_marks_open_runs_interrupted_and_blocks_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.sqlite"
            store = SqliteRunStore(path, clock=fixed_clock())
            begin(store)
            store.close()
            reopened = SqliteRunStore(path, clock=fixed_clock())
            self.assertEqual(reopened.recover_interrupted(), 1)
            self.assertEqual(reopened.run("run-a")["trace_state"], "interrupted")
            with self.assertRaises(TraceStoreError):
                reopened.append_event("run-a", "late", {})
            self.assertEqual(reopened.verify_trace("run-a"), ["run was interrupted before finalization"])
            reopened.close()

    def test_completed_run_is_intact_after_restart(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.sqlite"
            store = SqliteRunStore(path, clock=fixed_clock())
            begin(store)
            store.append_event("run-a", "decision", {"action": "Accept"})
            finish(store)
            store.close()
            reopened = SqliteRunStore(path, clock=fixed_clock())
            self.assertEqual(reopened.verify_trace("run-a"), [])
            self.assertEqual(reopened.run("run-a")["status"], "completed")
            reopened.close()

    def test_recovery_does_not_touch_complete_runs(self):
        store = new_store()
        begin(store, "done")
        finish(store, "done")
        begin(store, "open")
        self.assertEqual(store.recover_interrupted(), 1)
        self.assertEqual(store.run("done")["trace_state"], "complete")


class ExportTests(unittest.TestCase):
    def build(self):
        store = new_store()
        begin(store, "run-a")
        store.append_event("run-a", "decision", {"action": "Call", "model_id": "w"})
        finish(store, "run-a")
        begin(store, "run-b")
        finish(store, "run-b", status="failed")
        return store

    def test_export_is_reproducible_for_the_same_store(self):
        store = self.build()
        first, second = io.StringIO(), io.StringIO()
        store.export_jsonl(first)
        store.export_jsonl(second)
        self.assertEqual(first.getvalue(), second.getvalue())

    def test_export_is_identical_after_reopening_the_database(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.sqlite"
            store = SqliteRunStore(path, clock=fixed_clock())
            begin(store, "run-a")
            store.append_event("run-a", "decision", {"action": "Call"})
            finish(store, "run-a")
            before = io.StringIO()
            store.export_jsonl(before)
            store.close()
            reopened = SqliteRunStore(path, clock=fixed_clock())
            after = io.StringIO()
            reopened.export_jsonl(after)
            reopened.close()
            self.assertEqual(before.getvalue(), after.getvalue())

    def test_export_writes_one_valid_json_object_per_line(self):
        store = self.build()
        buffer = io.StringIO()
        count = store.export_jsonl(buffer)
        lines = buffer.getvalue().splitlines()
        self.assertEqual(len(lines), count)
        records = [json.loads(line) for line in lines]
        self.assertEqual({r["type"] for r in records}, {"run", "event"})
        self.assertTrue(all("run_id" in r for r in records if r["type"] == "event"))

    def test_export_to_file_uses_lf_and_utf8(self):
        store = self.build()
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "export.jsonl"
            store.export_jsonl(out)
            data = out.read_bytes()
            self.assertNotIn(b"\r\n", data)
            self.assertTrue(data.endswith(b"\n"))


if __name__ == "__main__":
    unittest.main()
