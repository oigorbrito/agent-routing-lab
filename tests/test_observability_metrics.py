"""Metric tests with a known, fully specified set of runs."""
import unittest

from cascade.contracts import Accept, Call, ModelResponse, RunRequest
from cascade.testing import FakeModel
from observability import SqliteRunStore, compute_metrics, observed_run
from observability.store import SqliteRunStore as Store


_OPEN_STORES = []


def _tracked(store):
    """Register a store so tearDownModule closes it (open SQLite handles leak and lock files)."""
    _OPEN_STORES.append(store)
    return store


def tearDownModule():
    while _OPEN_STORES:
        _OPEN_STORES.pop().close()


class Scripted:
    def __init__(self, actions):
        self.actions = list(actions)

    def decide(self, context):
        return self.actions.pop(0)


def ticks():
    value = iter(range(0, 100_000))
    return lambda: next(value) * 10.0


def req(run_tag, **overrides):
    values = dict(task=f"task {run_tag}", weak_model_id="weak", strong_model_id="strong", request_id=run_tag)
    values.update(overrides)
    return RunRequest(**values)


def fixture_store():
    """Five runs with known outcomes:

    r1 success, weak only, cost 0.10 known, tokens known
    r2 success, escalated to strong, cost 0.30 known, tokens known
    r3 failed (model error), no cost, no tokens
    r4 inconclusive (budget), cost unknown (model reported none)
    r5 success, weak only, cost unknown (model reported none)
    """
    s = _tracked(SqliteRunStore(":memory:"))

    def model(mid, answers, cost, estimate=0.1):
        return FakeModel(mid, answers, estimated_cost=estimate, actual_cost=cost)

    observed_run({"weak": model("weak", ["ok"], 0.10), "strong": model("strong", ["x"], 0.2)},
                 Scripted([Call("weak", "a"), Accept("ok")]), req("r1"), s, run_id="r1", monotonic=ticks())

    observed_run({"weak": model("weak", ["bad"], 0.10), "strong": model("strong", ["good"], 0.20)},
                 Scripted([Call("weak", "a"), Call("strong", "b"), Accept("ok")]), req("r2"), s,
                 run_id="r2", monotonic=ticks())

    observed_run({"weak": model("weak", [RuntimeError("boom")], None),
                  "strong": model("strong", ["x"], 0.2)},
                 Scripted([Call("weak", "a")]), req("r3"), s, run_id="r3", monotonic=ticks())

    class NoCost(FakeModel):
        def generate(self, task):
            self.calls += 1
            return ModelResponse(output="x", cost=None, cost_source="unknown")

    observed_run({"weak": NoCost("weak", [], estimated_cost=0.1),
                  "strong": model("strong", ["x"], 0.2)},
                 Scripted([Call("weak", "a"), Call("weak", "b")]), req("r4", max_calls=1), s,
                 run_id="r4", monotonic=ticks())

    observed_run({"weak": NoCost("weak", [], estimated_cost=0.1),
                  "strong": model("strong", ["x"], 0.2)},
                 Scripted([Call("weak", "a"), Accept("ok")]), req("r5"), s, run_id="r5", monotonic=ticks())
    return s


class MetricsTests(unittest.TestCase):
    def test_rates_and_counts_match_the_fixture(self):
        m = compute_metrics(fixture_store())
        self.assertEqual(m["total_runs"], 5)
        self.assertEqual(m["by_status"], {"failed": 1, "inconclusive": 1, "success": 3})
        self.assertAlmostEqual(m["success_rate"], 3 / 5)
        self.assertAlmostEqual(m["failure_rate"], 1 / 5)
        self.assertAlmostEqual(m["escalation_rate"], 1 / 5)

    def test_calls_per_run_counts_attempts(self):
        m = compute_metrics(fixture_store())
        # r1=1, r2=2, r3=1, r4=1 (max_calls=1), r5=1
        self.assertAlmostEqual(m["attempted_calls_per_run"], 6 / 5)

    def test_provider_cost_averages_only_known_runs(self):
        m = compute_metrics(fixture_store())
        self.assertEqual(m["provider_cost_known_runs"], 2)
        self.assertAlmostEqual(m["provider_cost_per_run"], (0.10 + 0.30) / 2)

    def test_estimated_cost_is_reported_separately_from_provider_cost(self):
        m = compute_metrics(fixture_store())
        self.assertGreaterEqual(m["estimated_cost_known_runs"], 1)
        self.assertNotEqual(m["estimated_cost_per_run"], m["provider_cost_per_run"])

    def test_tokens_average_only_runs_that_report_them(self):
        m = compute_metrics(fixture_store())
        self.assertEqual(m["tokens_known_runs"], 2)
        self.assertAlmostEqual(m["tokens_per_run"], (5 + 10) / 2)  # r1: 2+3; r2: (2+3)*2

    def test_per_model_latency_and_outcomes(self):
        m = compute_metrics(fixture_store())
        weak = m["per_model"]["weak"]
        self.assertEqual(weak["attempts"], 5)  # one weak attempt per run; r4 blocks its second call by max_calls
        self.assertIn("mean_duration_ms", weak)
        self.assertIsNotNone(m["per_model"]["strong"]["mean_duration_ms"])

    def test_open_and_interrupted_runs_are_reported_but_not_averaged(self):
        s = fixture_store()
        s.begin_run("open-run", request_id="o", weak_model_id="weak", strong_model_id="strong",
                    task_sha256="0" * 64, task_chars=1)
        m = compute_metrics(s)
        self.assertEqual(m["open_runs"], 1)
        self.assertEqual(m["total_runs"], 5)

    def test_empty_store_has_no_rates_rather_than_zero(self):
        m = compute_metrics(_tracked(SqliteRunStore(":memory:")))
        self.assertIsNone(m["success_rate"])
        self.assertIsNone(m["provider_cost_per_run"])
        self.assertIsNone(m["mean_run_latency_ms"])
        self.assertEqual(m["total_runs"], 0)


if __name__ == "__main__":
    unittest.main()
