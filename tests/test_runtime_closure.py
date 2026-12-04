"""Deterministic tests for runtime closure: timeouts, cancellation, budgets,
terminal states, uniform exception handling and concurrent budget boundaries.

No test uses wall-clock sleeps as a synchronization signal. Blocking models
wait on events that the test controls, so every asserted outcome is fixed by
the event order, not by timing. Deadlines are only used where a timeout is the
expected outcome, and the blocked call never returns before the deadline.
"""
import threading
import time
import unittest

from adapter_lab.contract import EvaluationRequest
from adapters.frugalgpt.llmcascade import FrugalGPTLLMCascadeAdapter
from cascade.contracts import (
    TERMINAL_STATUSES, Abort, Accept, Call, ModelResponse, Retry, RunRequest,
)
from cascade.engine import CascadeEngine
from cascade.guard import CancellationToken, invoke_guarded
from cascade.testing import FakeModel
from harness.runtime import HarnessRuntime, ModelBinding, NativeFrugalGPTBinding

WEAK, STRONG = "weak", "strong"


class Scripted:
    """Strategy that follows a fixed script of actions and counts its decisions."""

    def __init__(self, actions):
        self.actions = list(actions)
        self.decisions = 0

    def decide(self, context):
        self.decisions += 1
        return self.actions.pop(0) if self.actions else Abort("script exhausted")


def request(**overrides):
    values = dict(task="task", weak_model_id=WEAK, strong_model_id=STRONG, request_id="r1")
    values.update(overrides)
    return RunRequest(**values)


class GatedModel:
    """Blocks in generate() until released; records entry so tests can synchronize."""

    def __init__(self, model_id, *, estimated_cost=0.01, actual_cost=0.01, answer="late", on_enter=None):
        self.model_id = model_id
        self.estimated_cost = estimated_cost
        self.actual_cost = actual_cost
        self.answer = answer
        self.calls = 0
        self.entered = threading.Event()
        self.release = threading.Event()
        self._on_enter = on_enter
        self._lock = threading.Lock()

    def generate(self, task):
        with self._lock:
            self.calls += 1
        self.entered.set()
        if self._on_enter is not None:
            self._on_enter()
        self.release.wait(timeout=10)
        return ModelResponse(output=self.answer, cost=self.actual_cost, cost_source="test")


class StatelessModel:
    """Thread-safe fixed-cost model used for concurrent budget tests."""

    def __init__(self, model_id, cost):
        self.model_id = model_id
        self.estimated_cost = cost
        self._cost = cost
        self._lock = threading.Lock()
        self.calls = 0

    def generate(self, task):
        with self._lock:
            self.calls += 1
        return ModelResponse(output="answer", cost=self._cost, cost_source="test")


class UnknownCostModel:
    """Returns a response whose actual cost is unknown (None)."""

    def __init__(self, model_id):
        self.model_id = model_id
        self.estimated_cost = 0.01
        self.calls = 0

    def generate(self, task):
        self.calls += 1
        return ModelResponse(output="answer", cost=None, cost_source="unknown")


def retry_strategy_that_never_accepts():
    class RetryForever:
        def decide(self, context):
            return Retry(WEAK, "retry") if not context.history or context.history[-1].model_id == WEAK else Retry(STRONG, "retry")

    return RetryForever()


class GuardTests(unittest.TestCase):
    def test_completed_call_is_never_reported_as_timed_out(self):
        outcome = invoke_guarded(lambda: "value", timeout_ms=10_000, token=None)
        self.assertEqual((outcome.kind, outcome.value), ("ok", "value"))

    def test_exception_is_reported_as_error_not_raised(self):
        def boom():
            raise KeyError("provider down")

        outcome = invoke_guarded(boom, timeout_ms=10_000, token=None)
        self.assertEqual(outcome.kind, "error")
        self.assertIsInstance(outcome.error, KeyError)

    def test_blocked_call_times_out_and_its_late_result_is_discarded(self):
        release = threading.Event()
        finished = threading.Event()

        def blocked():
            release.wait(timeout=10)
            finished.set()
            return "late"

        try:
            outcome = invoke_guarded(blocked, timeout_ms=20, token=None)
            self.assertEqual(outcome.kind, "timeout")
        finally:
            release.set()
        self.assertTrue(finished.wait(timeout=10))

    def test_pre_cancelled_token_starts_no_call(self):
        token = CancellationToken()
        token.cancel()
        calls = []
        outcome = invoke_guarded(lambda: calls.append(1), timeout_ms=None, token=token)
        self.assertEqual(outcome.kind, "cancelled")
        self.assertFalse(outcome.started)
        self.assertEqual(calls, [])

    def test_timeout_must_be_positive(self):
        with self.assertRaises(ValueError):
            invoke_guarded(lambda: None, timeout_ms=0, token=None)


class EngineTimeoutTests(unittest.TestCase):
    def test_per_call_timeout_ends_run_as_timeout_with_unknown_cost(self):
        weak = GatedModel(WEAK)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["x"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "route"), Accept("done")]))
        try:
            result = engine.run(request(call_timeout_ms=20))
        finally:
            weak.release.set()
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.calls, ())
        self.assertIsNone(result.total_cost)
        self.assertIn("per-call timeout", result.reason)
        self.assertEqual(weak.calls, 1)
        self.assertIn("timeout", [event.event for event in result.trace])

    def test_no_call_is_made_after_a_timeout(self):
        weak = GatedModel(WEAK)
        strong = FakeModel(STRONG, ["must not run"], estimated_cost=0.01)
        strategy = Scripted([Call(WEAK, "a"), Call(STRONG, "b"), Accept("never")])
        engine = CascadeEngine({WEAK: weak, STRONG: strong}, strategy)
        try:
            result = engine.run(request(call_timeout_ms=20))
        finally:
            weak.release.set()
        self.assertEqual(result.status, "timeout")
        self.assertEqual(strong.calls, 0)
        self.assertEqual(strategy.decisions, 1)

    def test_run_elapsed_budget_interrupts_an_in_flight_call(self):
        weak = GatedModel(WEAK)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["x"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "a"), Accept("done")]))
        try:
            result = engine.run(request(max_elapsed_ms=20))
        finally:
            weak.release.set()
        self.assertEqual(result.status, "timeout")
        self.assertIn("run elapsed-time budget", result.reason)

    def test_worker_thread_terminates_after_abandoned_call_is_released(self):
        baseline = {t.ident for t in threading.enumerate()}
        weak = GatedModel(WEAK)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["x"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "a"), Accept("done")]))
        result = engine.run(request(call_timeout_ms=20))
        self.assertEqual(result.status, "timeout")
        weak.release.set()
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            leftover = [t for t in threading.enumerate() if t.ident not in baseline and t.name == "cascade-model-call"]
            if not leftover:
                break
            time.sleep(0.01)
        self.assertEqual(leftover, [])


class EngineCancellationTests(unittest.TestCase):
    def test_cancel_before_run_makes_no_call(self):
        token = CancellationToken()
        token.cancel()
        weak = FakeModel(WEAK, ["x"], estimated_cost=0.01)
        strategy = Scripted([Call(WEAK, "a")])
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)}, strategy)
        result = engine.run(request(), cancel=token)
        self.assertEqual(result.status, "aborted")
        self.assertEqual(weak.calls, 0)
        self.assertEqual(strategy.decisions, 0)

    def test_cancel_between_calls_prevents_any_further_call(self):
        token = CancellationToken()

        class CancelAfterFirst(FakeModel):
            def generate(self, task):
                response = super().generate(task)
                token.cancel()
                return response

        weak = CancelAfterFirst(WEAK, ["first"], estimated_cost=0.01)
        strong = FakeModel(STRONG, ["must not run"], estimated_cost=0.01)
        strategy = Scripted([Call(WEAK, "a"), Call(STRONG, "b"), Accept("never")])
        engine = CascadeEngine({WEAK: weak, STRONG: strong}, strategy)
        result = engine.run(request(), cancel=token)
        self.assertEqual(result.status, "aborted")
        self.assertEqual(len(result.calls), 1)
        self.assertEqual(strong.calls, 0)
        self.assertEqual(strategy.decisions, 1)

    def test_cancel_during_in_flight_call_aborts_promptly_and_discards_result(self):
        token = CancellationToken()
        weak = GatedModel(WEAK)
        strong = FakeModel(STRONG, ["must not run"], estimated_cost=0.01)
        engine = CascadeEngine({WEAK: weak, STRONG: strong},
                               Scripted([Call(WEAK, "a"), Call(STRONG, "b")]))
        outcome = {}
        runner = threading.Thread(target=lambda: outcome.update(result=engine.run(request(), cancel=token)))
        runner.start()
        self.assertTrue(weak.entered.wait(timeout=10))
        token.cancel()
        runner.join(timeout=10)
        weak.release.set()
        self.assertFalse(runner.is_alive())
        result = outcome["result"]
        self.assertEqual(result.status, "aborted")
        self.assertEqual(result.calls, ())
        self.assertIsNone(result.total_cost)
        self.assertEqual(weak.calls, 1)
        self.assertEqual(strong.calls, 0)


class FailedCallCostTests(unittest.TestCase):
    def test_failed_model_call_has_unknown_cost_not_zero(self):
        weak = FakeModel(WEAK, [RuntimeError("provider 500")], estimated_cost=0.01)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "try")]))
        result = engine.run(request())
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.total_cost)

    def test_successful_call_then_failed_escalation_has_unknown_total(self):
        weak = FakeModel(WEAK, ["answer"], estimated_cost=0.01, actual_cost=0.01)
        strong = FakeModel(STRONG, [RuntimeError("500")], estimated_cost=0.05)
        engine = CascadeEngine({WEAK: weak, STRONG: strong},
                               Scripted([Call(WEAK, "a"), Call(STRONG, "b")]))
        result = engine.run(request())
        self.assertEqual(result.status, "failed")
        self.assertEqual(len(result.calls), 1)
        self.assertIsNone(result.total_cost)


class EngineBudgetTests(unittest.TestCase):
    def test_retries_cannot_exceed_max_calls(self):
        weak = FakeModel(WEAK, ["a", "b", "c", "d"], estimated_cost=0.01)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["x"], estimated_cost=0.01)},
                               retry_strategy_that_never_accepts())
        result = engine.run(request(max_calls=3, max_depth=10))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(len(result.calls), 3)
        self.assertEqual(weak.calls, 3)

    def test_cost_budget_blocks_call_before_provider_is_invoked(self):
        weak = FakeModel(WEAK, ["x"], estimated_cost=0.10)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.10)},
                               Scripted([Call(WEAK, "a")]))
        result = engine.run(request(max_cost=0.05))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(weak.calls, 0)
        self.assertEqual(result.calls, ())

    def test_unknown_actual_cost_is_inconclusive_with_unknown_total(self):
        weak = UnknownCostModel(WEAK)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "a"), Accept("done")]))
        result = engine.run(request(max_cost=1.0))
        self.assertEqual(result.status, "inconclusive")
        self.assertIsNone(result.total_cost)

    def test_exact_budget_boundary_is_allowed_and_one_more_is_not(self):
        weak = FakeModel(WEAK, ["a", "b", "c"], estimated_cost=0.5)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.5)},
                               Scripted([Call(WEAK, "a"), Call(WEAK, "b"), Call(WEAK, "c")]))
        result = engine.run(request(max_cost=1.0, max_calls=5))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(len(result.calls), 2)
        self.assertAlmostEqual(result.total_cost, 1.0)


class UniformFailureTests(unittest.TestCase):
    def assertFailed(self, result):
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.final_answer)

    def test_model_exception_is_failed(self):
        weak = FakeModel(WEAK, [RuntimeError("provider 500")], estimated_cost=0.01)
        engine = CascadeEngine({WEAK: weak, STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "a")]))
        self.assertFailed(engine.run(request()))

    def test_strategy_exception_is_failed(self):
        class Broken:
            def decide(self, context):
                raise ValueError("adapter contract violated")

        engine = CascadeEngine({WEAK: FakeModel(WEAK, ["x"], estimated_cost=0.01),
                                STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)}, Broken())
        self.assertFailed(engine.run(request()))

    def test_invalid_model_response_type_is_failed(self):
        class BadModel(FakeModel):
            def generate(self, task):
                return "not a ModelResponse"

        engine = CascadeEngine({WEAK: BadModel(WEAK, [], estimated_cost=0.01),
                                STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Call(WEAK, "a")]))
        self.assertFailed(engine.run(request()))

    def test_accept_without_any_model_result_is_failed(self):
        engine = CascadeEngine({WEAK: FakeModel(WEAK, ["x"], estimated_cost=0.01),
                                STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Accept("nothing ran")]))
        self.assertFailed(engine.run(request()))

    def test_abort_is_aborted_not_failed(self):
        engine = CascadeEngine({WEAK: FakeModel(WEAK, ["x"], estimated_cost=0.01),
                                STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)},
                               Scripted([Abort("policy says stop")]))
        self.assertEqual(engine.run(request()).status, "aborted")

    def test_every_outcome_uses_the_closed_terminal_vocabulary(self):
        cases = [
            Scripted([Call(WEAK, "a"), Accept("ok")]),
            Scripted([Abort("stop")]),
            Scripted([Call(WEAK, "a")]),
        ]
        for strategy in cases:
            engine = CascadeEngine({WEAK: FakeModel(WEAK, ["x"], estimated_cost=0.01),
                                    STRONG: FakeModel(STRONG, ["y"], estimated_cost=0.01)}, strategy)
            self.assertIn(engine.run(request()).status, TERMINAL_STATUSES)


class ConcurrentBudgetTests(unittest.TestCase):
    def test_no_run_exceeds_its_cost_budget_under_concurrency(self):
        # 16 concurrent runs share one engine. Each run may spend at most 1.25;
        # every call costs 0.25 (exact in binary), so a run makes exactly 5 calls.
        engine = CascadeEngine(
            {WEAK: StatelessModel(WEAK, 0.25), STRONG: StatelessModel(STRONG, 0.25)},
            retry_strategy_that_never_accepts(),
        )
        results = []
        lock = threading.Lock()

        def worker():
            result = engine.run(request(max_cost=1.25, max_calls=100, max_depth=100))
            with lock:
                results.append(result)

        threads = [threading.Thread(target=worker) for _ in range(16)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)
        self.assertEqual(len(results), 16)
        for result in results:
            self.assertEqual(result.status, "inconclusive")
            self.assertLessEqual(result.total_cost, 1.25)
            self.assertEqual(len(result.calls), 5)
            self.assertEqual(result.total_cost, 1.25)

    def test_runs_do_not_share_budget_state(self):
        engine = CascadeEngine(
            {WEAK: StatelessModel(WEAK, 0.25), STRONG: StatelessModel(STRONG, 0.25)},
            retry_strategy_that_never_accepts(),
        )
        first = engine.run(request(max_cost=0.75, max_calls=100, max_depth=100))
        second = engine.run(request(max_cost=0.75, max_calls=100, max_depth=100))
        self.assertEqual(len(first.calls), len(second.calls))
        self.assertEqual(len(first.calls), 3)


class FrugalGPTClosureTests(unittest.TestCase):
    class _Native:
        """Minimal stand-in for LLMCascade that drives the provider bridge once."""

        def __init__(self, service):
            self.service = service
            self.LLMChain = None
            self.MyScores = {}
            self.prefix = ""
            self.cost = 0.0

        def get_completion(self, query, genparams):
            answer, cost = self.MyLLMEngine.get_completion(query, self.service, genparams), self.MyLLMEngine.get_cost()
            self.cost += cost
            return answer

        def get_cost(self):
            return self.cost

    def _runtime(self, provider):
        native = self._Native("cheap")
        adapter = FrugalGPTLLMCascadeAdapter(native, {"cheap": provider}, genparams=object())
        return HarnessRuntime(models={}, frugalgpt=NativeFrugalGPTBinding(adapter, object()),
                              execution_path="frugalgpt")

    def test_blocked_provider_call_becomes_timeout_with_trace(self):
        gate = threading.Event()
        entered = threading.Event()

        def provider(query, params):
            entered.set()
            gate.wait(timeout=10)
            return ("late", 0.1)

        runtime = self._runtime(provider)
        try:
            response = runtime.run({"request_id": "f1", "query": "q", "call_timeout_ms": 20})
        finally:
            gate.set()
        self.assertEqual(response.status, "timeout")
        self.assertIsNone(response.final_answer)
        self.assertIn("model_call_timeout", [item["event"] for item in response.model_calls])
        runtime.close()

    def test_cancel_before_frugalgpt_start_makes_no_provider_call(self):
        calls = []
        runtime = self._runtime(lambda query, params: calls.append(query) or ("x", 0.1))
        token = CancellationToken()
        token.cancel()
        response = runtime.run({"request_id": "f2", "query": "q"}, cancel=token)
        self.assertEqual(response.status, "aborted")
        self.assertEqual(calls, [])
        runtime.close()

    def test_cancel_during_provider_call_aborts(self):
        entered = threading.Event()
        gate = threading.Event()
        token = CancellationToken()

        def provider(query, params):
            entered.set()
            gate.wait(timeout=10)
            return ("late", 0.1)

        runtime = self._runtime(provider)
        outcome = {}
        runner = threading.Thread(target=lambda: outcome.update(r=runtime.run({"request_id": "f3", "query": "q"}, cancel=token)))
        runner.start()
        self.assertTrue(entered.wait(timeout=10))
        token.cancel()
        runner.join(timeout=10)
        gate.set()
        self.assertEqual(outcome["r"].status, "aborted")
        runtime.close()

    def test_adapter_exception_is_uniformly_failed(self):
        def provider(query, params):
            raise ConnectionError("upstream reset")

        runtime = self._runtime(provider)
        response = runtime.run({"request_id": "f4", "query": "q"})
        self.assertEqual(response.status, "failed")
        self.assertIn("ConnectionError", response.reason)
        runtime.close()

    def test_invalid_timeout_option_is_rejected_by_adapter(self):
        native = self._Native("cheap")
        adapter = FrugalGPTLLMCascadeAdapter(native, {"cheap": lambda q, p: ("x", 0.1)}, genparams=object())
        with self.assertRaises(ValueError):
            adapter.evaluate(EvaluationRequest(input={"query": "q"}, options={"call_timeout_ms": 0}))


if __name__ == "__main__":
    unittest.main()
