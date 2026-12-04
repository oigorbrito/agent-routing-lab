"""End-to-end integration and resilience: real engine, real HTTP adapters, local simulator only.

The simulator binds to 127.0.0.1. These tests make no external connection,
use no credential and incur no cost. They establish behaviour of the harness
against the simulator, not against any real provider.
"""
import io
import json
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from adapters.http_model import HttpModel, HttpModelConfig
from cascade.contracts import RunRequest, TERMINAL_STATUSES
from cascade.engine import CascadeEngine
from cascade.guard import CancellationToken
from cascade.strategies import WeakFirstStrategy
from simulation import smoke
from simulation.provider import Drop, FakeProvider, Hang, Respond, Success

WEAK, STRONG = "sim-weak", "sim-strong"
KEY = "sim-key-not-a-secret"


def model(base_url, model_id, **overrides):
    values = dict(base_url=base_url, model_id=model_id, api_key=KEY, attempt_timeout_s=2.0,
                  total_timeout_s=10.0, max_attempts=3, backoff_base_s=0.01, backoff_cap_s=0.02,
                  estimated_cost=0.01)
    values.update(overrides)
    return HttpModel(HttpModelConfig(**values))


def engine_for(base_url, **overrides):
    models = {WEAK: model(base_url, WEAK, **overrides), STRONG: model(base_url, STRONG, **overrides)}
    return CascadeEngine(models, WeakFirstStrategy(lambda task, answer: answer.startswith("strong")))


def request(request_id="r", **kwargs):
    return RunRequest(task="integration task", weak_model_id=WEAK, strong_model_id=STRONG,
                      request_id=request_id, max_calls=4, **kwargs)


class ConcurrencyTests(unittest.TestCase):
    def test_concurrent_runs_are_isolated_and_each_makes_exactly_two_requests(self):
        with FakeProvider() as provider:
            # Explicit answers: the default "<model>-answer" text would not satisfy the verifier.
            provider.script(WEAK, [Success(output="weak-answer")] * 12)
            provider.script(STRONG, [Success(output="strong-answer")] * 12)
            results, errors = [], []
            lock = threading.Lock()

            def run(index):
                try:
                    result = engine_for(provider.base_url).run(request(f"c{index}"))
                    with lock:
                        results.append(result)
                except Exception as exc:  # pragma: no cover - reported below
                    with lock:
                        errors.append(exc)

            threads = [threading.Thread(target=run, args=(i,)) for i in range(12)]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(timeout=60)
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 12)
            for result in results:
                self.assertEqual(result.status, "success")
                self.assertTrue(result.final_answer.startswith("strong"))
            self.assertEqual(len(provider.requests(WEAK)), 12)
            self.assertEqual(len(provider.requests(STRONG)), 12)


class WireLevelCancellationTests(unittest.TestCase):
    def test_no_request_reaches_the_provider_after_a_run_is_cancelled(self):
        release = threading.Event()
        try:
            with FakeProvider() as provider:
                provider.script(WEAK, [Hang(release), Success(output="weak-answer"), Success(output="strong-answer")])
                token = CancellationToken()
                engine = engine_for(provider.base_url, attempt_timeout_s=5.0, total_timeout_s=10.0)
                timer = threading.Timer(0.2, token.cancel)
                timer.start()
                try:
                    result = engine.run(request("cancelled"), cancel=token)
                    self.assertEqual(result.status, "aborted")
                finally:
                    timer.cancel()
                    release.set()
                time.sleep(0.3)
                seen = len(provider.requests())
                time.sleep(0.3)
                self.assertEqual(len(provider.requests()), seen)
        finally:
            release.set()


class RecoveryTests(unittest.TestCase):
    def test_a_provider_interrupted_mid_escalation_does_not_affect_the_next_run(self):
        with FakeProvider() as provider:
            provider.script(WEAK, [Success(output="weak-answer"), Success(output="weak-answer")])
            provider.script(STRONG, [Drop(), Drop(), Drop(), Success(output="strong-answer")])
            first = engine_for(provider.base_url).run(request("interrupted"))
            self.assertEqual(first.status, "failed")
            self.assertIsNone(first.total_cost)
            second = engine_for(provider.base_url).run(request("recovered"))
            self.assertEqual(second.status, "success")
            self.assertEqual(second.final_answer, "strong-answer")
            self.assertEqual(len(provider.requests(STRONG)), 4)

    def test_failed_run_leaves_no_leaked_worker_threads(self):
        baseline = {t.ident for t in threading.enumerate() if t.name == "cascade-model-call"}
        with FakeProvider() as provider:
            provider.script(WEAK, [Respond(500)] * 3)
            engine_for(provider.base_url).run(request("leak-check"))
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            leftover = [t for t in threading.enumerate()
                        if t.name == "cascade-model-call" and t.ident not in baseline and t.is_alive()]
            if not leftover:
                break
            time.sleep(0.01)
        self.assertEqual(leftover, [])


class SmokeCommandTests(unittest.TestCase):
    def test_every_scenario_meets_its_expectation_and_the_report_is_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "smoke.json"
            output = io.StringIO()
            with redirect_stdout(output):
                code = smoke.main(["--report", str(report)])
            self.assertEqual(code, 0, output.getvalue())
            data = json.loads(report.read_text(encoding="utf-8"))
        self.assertTrue(data["all_passed"])
        self.assertEqual(len(data["scenarios"]), len(smoke.SCENARIOS))
        for row in data["scenarios"]:
            with self.subTest(row["scenario"]):
                self.assertIn(row["status"], TERMINAL_STATUSES)
                self.assertIn("duration_ms", row)
                self.assertTrue(row["reason"])
                self.assertIn("local simulator", row["evidence"])

    def test_unknown_scenario_is_rejected(self):
        with self.assertRaises(SystemExit):
            smoke.main(["--only", "does_not_exist"])

    def test_simulator_listens_only_on_loopback(self):
        with FakeProvider() as provider:
            self.assertTrue(provider.base_url.startswith("http://127.0.0.1:"))


if __name__ == "__main__":
    unittest.main()
