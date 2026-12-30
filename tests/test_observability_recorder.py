"""Recorder tests: traces are structured, correlated, redacted and honest about cost and tokens."""
import io
import json
import unittest

from cascade.contracts import ModelResponse, Retry, RunRequest, Accept, Call
from cascade.strategies import WeakFirstStrategy
from cascade.testing import FakeModel
from observability import SqliteRunStore, observed_run
from observability.recorder import _Ledger


_OPEN_STORES = []


def _tracked(store):
    """Register a store so tearDownModule closes it (open SQLite handles leak and lock files)."""
    _OPEN_STORES.append(store)
    return store


def tearDownModule():
    while _OPEN_STORES:
        _OPEN_STORES.pop().close()

SECRET = "ZZZSECRET999"


def clock():
    counter = iter(range(1, 100_000))
    return lambda: f"2026-01-01T00:00:{next(counter):05d}Z"


def monotonic_ticks(step=2.0):
    value = iter(range(0, 100_000))
    return lambda: next(value) * step


def store():
    return _tracked(SqliteRunStore(":memory:", clock=clock()))


def request(task="summarise the report", **overrides):
    values = dict(task=task, weak_model_id="weak", strong_model_id="strong", request_id="req-1")
    values.update(overrides)
    return RunRequest(**values)


class ScriptedStrategy:
    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, context):
        return self.actions.pop(0)


class RecorderTests(unittest.TestCase):
    def test_escalated_success_is_fully_correlated(self):
        s = store()
        models = {
            "weak": FakeModel("weak", ["bad"], estimated_cost=0.01, actual_cost=0.01),
            "strong": FakeModel("strong", ["good"], estimated_cost=0.10, actual_cost=0.09),
        }
        result, run_id = observed_run(models, WeakFirstStrategy(lambda t, a: a == "good"), request(), s,
                                      run_id="run-1", monotonic=monotonic_ticks())
        self.assertEqual(result.status, "success")
        kinds = [e["kind"] for e in s.events("run-1")]
        self.assertEqual(kinds, [
            "run_started", "decision", "call_started", "call_returned", "decision", "escalation",
            "call_started", "call_returned", "decision", "run_finished",
        ])
        starts = {e["call_id"]: e for e in s.events("run-1") if e["kind"] == "call_started"}
        returns = {e["call_id"]: e for e in s.events("run-1") if e["kind"] == "call_returned"}
        self.assertEqual(set(starts), set(returns))
        self.assertEqual(s.verify_trace("run-1"), [])
        self.assertEqual(s.run("run-1")["escalation_count"], 1)

    def test_estimated_and_provider_costs_are_kept_separate(self):
        s = store()
        models = {
            "weak": FakeModel("weak", ["bad"], estimated_cost=0.10, actual_cost=0.07),
            "strong": FakeModel("strong", ["good"], estimated_cost=0.50, actual_cost=0.40),
        }
        observed_run(models, WeakFirstStrategy(lambda t, a: a == "good"), request(), s,
                     run_id="run-c", monotonic=monotonic_ticks())
        calls = s.calls("run-c")
        self.assertEqual([c["estimated_cost"] for c in calls], [0.10, 0.50])
        self.assertEqual([c["provider_cost"] for c in calls], [0.07, 0.40])
        run = s.run("run-c")
        self.assertAlmostEqual(run["total_cost"], 0.47)
        self.assertAlmostEqual(run["estimated_total_cost"], 0.60)

    def test_unreported_provider_cost_is_recorded_as_unknown_not_zero(self):
        class NoCostModel(FakeModel):
            def generate(self, task):
                return ModelResponse(output="good", cost=None, cost_source="unknown")

        s = store()
        models = {"weak": NoCostModel("weak", [], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        result, _ = observed_run(models, ScriptedStrategy([Call("weak", "a"), Accept("ok")]),
                                 request(), s, run_id="run-u", monotonic=monotonic_ticks())
        self.assertIsNone(result.total_cost)
        self.assertIsNone(s.calls("run-u")[0]["provider_cost"])
        self.assertIsNone(s.run("run-u")["total_cost"])

    def test_tokens_are_not_invented_when_the_model_reports_none(self):
        class SilentModel(FakeModel):
            def generate(self, task):
                return ModelResponse(output="good", cost=0.01, cost_source="test")

        s = store()
        models = {"weak": SilentModel("weak", [], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        observed_run(models, ScriptedStrategy([Call("weak", "a"), Accept("ok")]), request(), s,
                     run_id="run-t", monotonic=monotonic_ticks())
        self.assertIsNone(s.calls("run-t")[0]["input_tokens"])
        self.assertIsNone(s.run("run-t")["input_tokens"])
        self.assertIsNone(s.run("run-t")["output_tokens"])

    def test_reported_tokens_are_recorded(self):
        s = store()
        models = {"weak": FakeModel("weak", ["good"], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        observed_run(models, ScriptedStrategy([Call("weak", "a"), Accept("ok")]), request(), s,
                     run_id="run-tok", monotonic=monotonic_ticks())
        run = s.run("run-tok")
        self.assertEqual((run["input_tokens"], run["output_tokens"]), (2, 3))

    def test_model_exception_is_failed_with_redacted_message(self):
        s = store()
        models = {"weak": FakeModel("weak", [RuntimeError(f"auth rejected token={SECRET}")], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        result, _ = observed_run(models, ScriptedStrategy([Call("weak", "a")]), request(), s,
                                 run_id="run-e", monotonic=monotonic_ticks())
        self.assertEqual(result.status, "failed")
        failed = [e for e in s.events("run-e") if e["kind"] == "call_failed"]
        self.assertEqual(failed[0]["payload"]["error_type"], "RuntimeError")
        self.assertNotIn(SECRET, json.dumps(s.events("run-e")))
        self.assertEqual(s.calls("run-e")[0]["outcome"], "error")

    def test_strategy_exception_is_recorded_and_run_failed(self):
        class Broken:
            def decide(self, context):
                raise ValueError("policy crashed")

        s = store()
        models = {"weak": FakeModel("weak", ["x"], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["y"], estimated_cost=0.1)}
        result, _ = observed_run(models, Broken(), request(), s, run_id="run-s", monotonic=monotonic_ticks())
        self.assertEqual(result.status, "failed")
        self.assertIn("strategy_failed", [e["kind"] for e in s.events("run-s")])
        self.assertEqual(s.verify_trace("run-s"), [])

    def test_retries_are_recorded_and_counted(self):
        s = store()
        models = {"weak": FakeModel("weak", ["a", "b"], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        result, _ = observed_run(models, ScriptedStrategy([Call("weak", "first"), Retry("weak", "again"), Accept("done")]),
                                 request(max_calls=5), s, run_id="run-r", monotonic=monotonic_ticks())
        self.assertEqual(s.run("run-r")["retry_count"], 1)
        self.assertIn("retry", [e["kind"] for e in s.events("run-r")])

    def test_budget_stop_is_recorded_as_inconclusive(self):
        s = store()
        models = {"weak": FakeModel("weak", ["a", "b", "c"], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        result, _ = observed_run(models, ScriptedStrategy([Call("weak", "a"), Call("weak", "b"), Call("weak", "c")]),
                                 request(max_calls=2), s, run_id="run-b", monotonic=monotonic_ticks())
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(s.run("run-b")["attempted_calls"], 2)
        self.assertEqual(s.verify_trace("run-b"), [])

    def test_rejected_run_is_still_recorded_and_error_propagates(self):
        s = store()
        models = {"weak": FakeModel("weak", ["x"], estimated_cost=0.01)}
        with self.assertRaises(ValueError):
            observed_run(models, ScriptedStrategy([Accept("x")]), request(), s, run_id="run-x",
                         monotonic=monotonic_ticks())
        run = s.run("run-x")
        self.assertEqual(run["status"], "failed")
        self.assertEqual(run["trace_state"], "complete")
        self.assertEqual(s.verify_trace("run-x"), [])

    def test_task_text_is_never_stored_only_its_digest(self):
        s = store()
        task = "private customer question about account 12345"
        models = {"weak": FakeModel("weak", ["good"], estimated_cost=0.01),
                  "strong": FakeModel("strong", ["x"], estimated_cost=0.1)}
        observed_run(models, ScriptedStrategy([Call("weak", "a"), Accept("ok")]), request(task=task), s,
                     run_id="run-p", monotonic=monotonic_ticks())
        buffer = io.StringIO()
        s.export_jsonl(buffer)
        self.assertNotIn("private customer question", buffer.getvalue())
        self.assertEqual(len(s.run("run-p")["task_sha256"]), 64)


class LedgerLateResultTests(unittest.TestCase):
    def test_result_arriving_after_finalization_is_discarded_and_counted(self):
        s = store()
        s.begin_run("run-late", request_id="r", weak_model_id="w", strong_model_id="s",
                    task_sha256="0" * 64, task_chars=1)
        ledger = _Ledger(s, "run-late", monotonic_ticks())
        attempt = ledger.open_attempt("w", "weak", 0.01)
        ledger.close()  # finalization happens here; attempt is still in flight
        ledger.succeed(attempt, ModelResponse(output="late", cost=0.01, cost_source="test"))
        self.assertEqual(s.run("run-late")["late_events_discarded"], 1)
        kinds = [e["kind"] for e in s.events("run-late")]
        self.assertNotIn("call_returned", kinds)
        self.assertEqual(attempt.outcome, "not_returned")


if __name__ == "__main__":
    unittest.main()
