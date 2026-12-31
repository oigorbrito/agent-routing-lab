import unittest

from cascade import (
    Accept, Call, CascadeEngine, Retry, RunRequest, WeakFirstStrategy,
)
from cascade.testing import FakeModel


class CascadeEngineTests(unittest.TestCase):
    def make_engine(self, weak_outputs, strong_outputs, verifier=lambda task, answer: answer == "accepted"):
        weak = FakeModel("weak", weak_outputs, estimated_cost=0.01)
        strong = FakeModel("strong", strong_outputs, estimated_cost=0.10)
        return CascadeEngine({"weak": weak, "strong": strong}, WeakFirstStrategy(verifier)), weak, strong

    def request(self, **kwargs):
        return RunRequest("solve this", "weak", "strong", request_id="test-1", **kwargs)

    def test_weak_answer_accepted_without_escalation(self):
        engine, weak, strong = self.make_engine(["accepted"], ["unused"])
        result = engine.run(self.request())
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "accepted")
        self.assertEqual([c.model_id for c in result.calls], ["weak"])
        self.assertEqual(strong.calls, 0)
        self.assertEqual(result.total_cost, 0.01)
        self.assertEqual(
            [event.event for event in result.trace],
            ["decision", "model_call", "decision", "terminal"],
        )

    def test_rejected_weak_answer_escalates_to_strong(self):
        engine, weak, strong = self.make_engine(["weak answer"], ["accepted"])
        result = engine.run(self.request())
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "accepted")
        self.assertEqual([call.model_id for call in result.calls], ["weak", "strong"])
        self.assertEqual([call.depth for call in result.calls], [1, 2])
        self.assertAlmostEqual(result.total_cost, 0.11)

    def test_call_limit_stops_before_extra_invocation(self):
        engine, weak, strong = self.make_engine(["no"], ["accepted"])
        result = engine.run(self.request(max_calls=1))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(weak.calls, 1)
        self.assertEqual(strong.calls, 0)

    def test_depth_limit_stops_escalation(self):
        engine, weak, strong = self.make_engine(["no"], ["accepted"])
        result = engine.run(self.request(max_depth=1))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(strong.calls, 0)

    def test_cost_budget_prevents_unaffordable_escalation(self):
        engine, weak, strong = self.make_engine(["no"], ["accepted"])
        result = engine.run(self.request(max_cost=0.05))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(weak.calls, 1)
        self.assertEqual(strong.calls, 0)
        self.assertEqual(result.total_cost, 0.01)

    def test_provider_failure_is_explicit(self):
        engine, weak, strong = self.make_engine([RuntimeError("provider down")], ["accepted"])
        result = engine.run(self.request())
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.final_answer)
        self.assertIn("provider down", result.reason)
        self.assertEqual(result.trace[-2].event, "failure")

    def test_cost_budget_fails_closed_when_estimate_missing(self):
        weak = FakeModel("weak", ["accepted"], estimated_cost=None)
        strong = FakeModel("strong", ["accepted"], estimated_cost=0.10)
        engine = CascadeEngine(
            {"weak": weak, "strong": strong},
            WeakFirstStrategy(lambda task, answer: True),
        )
        result = engine.run(self.request(max_cost=1.0))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(weak.calls, 0)

    def test_retry_reuses_depth_and_records_each_call(self):
        weak = FakeModel("weak", ["first", "accepted"], estimated_cost=0.01)
        strong = FakeModel("strong", ["unused"], estimated_cost=0.10)

        class RetryOnce:
            def decide(self, context):
                if not context.history:
                    return Call("weak", "initial")
                if len(context.history) == 1:
                    return Retry("weak", "retry weak tier")
                return Accept("accepted after retry")

        result = CascadeEngine(
            {"weak": weak, "strong": strong}, RetryOnce()
        ).run(self.request())
        self.assertEqual(result.status, "success")
        self.assertEqual([call.depth for call in result.calls], [1, 1])
        self.assertEqual([call.model_id for call in result.calls], ["weak", "weak"])
        self.assertAlmostEqual(result.total_cost, 0.02)

    def test_strong_rejection_aborts_without_hidden_fallback(self):
        engine, weak, strong = self.make_engine(
            ["bad weak"], ["bad strong"], verifier=lambda task, answer: False
        )
        result = engine.run(self.request())
        self.assertEqual(result.status, "aborted")
        self.assertEqual(len(result.calls), 2)
        self.assertIsNone(result.final_answer)

    def test_strategy_cannot_select_unregistered_tier(self):
        class InvalidStrategy:
            def decide(self, context):
                return Call("unregistered", "invalid route")

        weak = FakeModel("weak", ["unused"], estimated_cost=0.01)
        strong = FakeModel("strong", ["unused"], estimated_cost=0.10)
        result = CascadeEngine(
            {"weak": weak, "strong": strong}, InvalidStrategy()
        ).run(self.request())
        self.assertEqual(result.status, "failed")
        self.assertEqual(weak.calls + strong.calls, 0)

    def test_actual_cost_overrun_is_reported_after_the_call(self):
        weak = FakeModel(
            "weak", ["accepted"], estimated_cost=0.01, actual_cost=0.08
        )
        strong = FakeModel("strong", ["unused"], estimated_cost=0.10)
        engine = CascadeEngine(
            {"weak": weak, "strong": strong},
            WeakFirstStrategy(lambda task, answer: True),
        )
        result = engine.run(self.request(max_cost=0.05))
        self.assertEqual(result.status, "inconclusive")
        self.assertEqual(weak.calls, 1)
        self.assertAlmostEqual(result.total_cost, 0.08)

    def test_elapsed_budget_is_enforced_during_a_call_and_late_result_is_discarded(self):
        import threading

        release = threading.Event()

        class GatedModel(FakeModel):
            def generate(self, task):
                self.calls += 1
                release.wait(timeout=10)
                return super().generate(task)

        weak = GatedModel("weak", ["late"], estimated_cost=0.01)
        strong = FakeModel("strong", ["unused"], estimated_cost=0.10)
        engine = CascadeEngine(
            {"weak": weak, "strong": strong},
            WeakFirstStrategy(lambda task, answer: True),
        )
        try:
            result = engine.run(self.request(max_elapsed_ms=20))
        finally:
            release.set()
        self.assertEqual(result.status, "timeout")
        self.assertEqual(result.calls, ())
        self.assertIsNone(result.final_answer)
        self.assertEqual(weak.calls, 1)
        self.assertIn("run elapsed-time budget", result.reason)

    def test_invalid_request_rejected(self):
        with self.assertRaises(ValueError):
            RunRequest("", "weak", "strong")


class FailedCallCostTests(unittest.TestCase):
    def test_failed_model_call_has_unknown_cost_not_zero(self):
        from cascade.contracts import Call
        weak = FakeModel("weak", [RuntimeError("provider 500")], estimated_cost=0.01)
        strong = FakeModel("strong", ["unused"], estimated_cost=0.01)

        class Once:
            def decide(self, context):
                return Call("weak", "try weak")

        result = CascadeEngine({"weak": weak, "strong": strong}, Once()).run(
            RunRequest(task="t", weak_model_id="weak", strong_model_id="strong", request_id="f1")
        )
        self.assertEqual(result.status, "failed")
        self.assertIsNone(result.total_cost)



class CallPromptOverrideTests(unittest.TestCase):
    class _Once:
        def __init__(self, task):
            self.task = task

        def decide(self, context):
            if not context.history:
                return Call("weak", "override prompt", task=self.task)
            return Accept("done")

    def run_with(self, task):
        weak = FakeModel("weak", ["answer"], estimated_cost=0.01)
        weak.prompts = []
        original = weak.generate

        def recording_generate(prompt):
            weak.prompts.append(prompt)
            return original(prompt)

        weak.generate = recording_generate
        strong = FakeModel("strong", [], estimated_cost=0.10)
        engine = CascadeEngine({"weak": weak, "strong": strong}, self._Once(task))
        return engine.run(RunRequest("original task", "weak", "strong")), weak

    def test_call_task_replaces_the_prompt_for_that_call(self):
        result, weak = self.run_with("repair this")
        self.assertEqual(result.status, "success")
        self.assertEqual(weak.prompts, ["repair this"])

    def test_empty_call_task_fails_before_the_model_is_called(self):
        for task in ("", "   "):
            with self.subTest(task=task):
                result, weak = self.run_with(task)
                self.assertEqual(result.status, "failed")
                self.assertIn("empty prompt", result.reason)
                self.assertEqual(weak.calls, 0)


if __name__ == "__main__":
    unittest.main()
