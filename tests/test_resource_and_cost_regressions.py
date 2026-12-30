"""Regression tests for audit items: SQLite handles are closed, and run cost totals are exact."""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from cascade.contracts import RunRequest
from cascade.engine import CascadeEngine
from cascade.strategies import WeakFirstStrategy
from cascade.testing import FakeModel
from memory.ekv import SQLiteEkvMemory
from observability import SqliteRunStore


class ContextManagerTests(unittest.TestCase):
    def test_run_store_closes_on_exit_even_after_an_error(self):
        with self.assertRaises(RuntimeError):
            with SqliteRunStore(":memory:") as store:
                raise RuntimeError("boom")
        with self.assertRaises(sqlite3.ProgrammingError):
            store.runs()

    def test_memory_store_closes_on_exit(self):
        with SQLiteEkvMemory() as memory:
            memory.storage_bytes()
        with self.assertRaises(sqlite3.ProgrammingError):
            memory.storage_bytes()

    def test_a_closed_file_store_can_be_reopened_and_removed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.sqlite"
            with SqliteRunStore(str(path)):
                pass
            with SqliteRunStore(str(path)) as again:
                self.assertEqual(again.runs(), [])
            path.unlink()  # fails on Windows while a handle is still open


class ExactCostTotalTests(unittest.TestCase):
    def test_reported_decimal_costs_sum_without_binary_rounding_noise(self):
        models = {
            "weak": FakeModel("weak", ["draft"], estimated_cost=0.01, actual_cost=0.01),
            "strong": FakeModel("strong", ["final"], estimated_cost=0.05, actual_cost=0.05),
        }
        result = CascadeEngine(models, WeakFirstStrategy(lambda _t, answer: answer == "final")).run(
            RunRequest(task="t", weak_model_id="weak", strong_model_id="strong"))
        self.assertEqual(result.status, "success")
        self.assertEqual(result.total_cost, 0.06)  # 0.01 + 0.05 in float is 0.060000000000000005


if __name__ == "__main__":
    unittest.main()
