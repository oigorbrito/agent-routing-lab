import time
import unittest

from cascade import (
    CascadeEngine,
    ModelResponse,
    RunRequest,
    VerifierGatedSpecialistStrategy,
    VerifierOutcome,
    VerifierVerdict,
    WeakFirstStrategy,
)
from cascade.testing import FakeModel


class RecordingModel:
    """Returns fixed outputs and records every prompt it receives."""

    def __init__(self, model_id, outputs):
        self.model_id = model_id
        self.estimated_cost = 0.01
        self.outputs = list(outputs)
        self.prompts = []

    def generate(self, task):
        self.prompts.append(task)
        return ModelResponse(output=self.outputs.pop(0), cost=0.01, cost_source="fixture")


def gated(verifier, **kwargs):
    return VerifierGatedSpecialistStrategy(
        verifier,
        harness_tool_use_capable=True,
        tool_use_evidence="fixture:tool-use-qualification-v1",
        **kwargs,
    )


class VerifierGatedSpecialistTests(unittest.TestCase):
    def run_case(self, weak_output, strong_output, outcomes, verifier=None, **limits):
        weak = FakeModel("specialist", [weak_output], estimated_cost=0.01)
        strong = FakeModel("harness", [strong_output], estimated_cost=0.10)
        sequence = iter(outcomes)
        strategy = VerifierGatedSpecialistStrategy(
            verifier or (lambda task, answer: next(sequence)),
            harness_tool_use_capable=True,
            tool_use_evidence="fixture:tool-use-qualification-v1",
        )
        result = CascadeEngine({"specialist": weak, "harness": strong}, strategy).run(
            RunRequest("solve task", "specialist", "harness", request_id="fixture", **limits)
        )
        return result, weak, strong

    def test_accept_returns_specialist_without_escalation(self):
        result, weak, strong = self.run_case(
            "specialist answer", "unused", [VerifierOutcome.ACCEPT]
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "specialist answer")
        self.assertEqual([call.model_id for call in result.calls], ["specialist"])
        self.assertEqual(strong.calls, 0)

    def test_reject_escalates_to_harness_and_accepts_verified_result(self):
        result, weak, strong = self.run_case(
            "weak answer", "harness answer",
            [VerifierOutcome.REJECT, VerifierOutcome.ACCEPT],
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "harness answer")
        self.assertEqual([call.model_id for call in result.calls], ["specialist", "harness"])

    def test_inconclusive_escalates_to_harness(self):
        result, _, strong = self.run_case(
            "uncertain answer", "verified answer",
            [VerifierOutcome.INCONCLUSIVE, VerifierOutcome.ACCEPT],
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(strong.calls, 1)

    def test_rejected_harness_result_is_not_accepted(self):
        result, _, _ = self.run_case(
            "weak answer", "bad harness answer",
            [VerifierOutcome.REJECT, VerifierOutcome.INCONCLUSIVE],
        )
        self.assertEqual(result.status, "aborted")
        self.assertIsNone(result.final_answer)

    def test_harness_without_demonstrated_tool_use_is_ineligible(self):
        with self.assertRaisesRegex(ValueError, "demonstrated tool-use"):
            VerifierGatedSpecialistStrategy(
                lambda task, answer: VerifierOutcome.ACCEPT,
                harness_tool_use_capable=False,
                tool_use_evidence="",
            )

    def test_missing_tool_use_evidence_is_ineligible(self):
        with self.assertRaisesRegex(ValueError, "tool_use_evidence"):
            VerifierGatedSpecialistStrategy(
                lambda task, answer: VerifierOutcome.ACCEPT,
                harness_tool_use_capable=True,
                tool_use_evidence="",
            )

    def test_invalid_verifier_result_fails_closed(self):
        result, _, strong = self.run_case(
            "specialist answer", "unused", ["maybe"]
        )
        self.assertEqual(result.status, "aborted")
        self.assertEqual(strong.calls, 0)

    def test_verifier_exception_fails_the_run_with_the_original_error(self):
        def broken(task, answer):
            raise ConnectionError("verifier down")

        for limits in ({}, {"max_elapsed_ms": 5000.0}):
            with self.subTest(limits=limits):
                result, _, strong = self.run_case("specialist answer", "unused", [], broken, **limits)
                self.assertEqual(result.status, "failed")
                self.assertIn("ConnectionError: verifier down", result.reason)
                self.assertEqual(strong.calls, 0)

    def test_slow_verifier_cannot_accept_after_the_run_budget_expires(self):
        def slow_accept(task, answer):
            time.sleep(0.3)
            return VerifierOutcome.ACCEPT

        started = time.monotonic()
        result, _, strong = self.run_case(
            "specialist answer", "unused", [], slow_accept, max_elapsed_ms=50.0
        )
        self.assertLess(time.monotonic() - started, 0.25)
        self.assertEqual(result.status, "inconclusive")
        self.assertIsNone(result.final_answer)
        self.assertEqual(strong.calls, 0)
        decision = [event for event in result.trace if event.event == "decision"][-1]
        self.assertIn("verifier exceeded the run elapsed-time budget", decision.reason)

    def test_verifier_over_the_per_call_timeout_escalates_as_inconclusive(self):
        calls = []

        def slow_on_specialist(task, answer):
            calls.append(answer)
            if answer == "specialist answer":
                time.sleep(0.3)
            return VerifierOutcome.ACCEPT

        result, _, strong = self.run_case(
            "specialist answer", "harness answer", [], slow_on_specialist, call_timeout_ms=50.0
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "harness answer")
        self.assertEqual(strong.calls, 1)

    def test_harness_verifier_timeout_aborts(self):
        def slow_on_harness(task, answer):
            if answer == "harness answer":
                time.sleep(0.3)
                return VerifierOutcome.ACCEPT
            return VerifierOutcome.REJECT

        result, _, strong = self.run_case(
            "weak answer", "harness answer", [], slow_on_harness, call_timeout_ms=50.0
        )
        self.assertEqual(result.status, "aborted")
        self.assertIsNone(result.final_answer)
        self.assertIn("inconclusive (verifier exceeded the per-call timeout)", result.reason)


class HarnessRepairTests(unittest.TestCase):
    def run_pair(self, strategy, verifier_log=None):
        weak = RecordingModel("specialist", ["def f(): return 1"])
        strong = RecordingModel("harness", ["def f(): return 2"])
        result = CascadeEngine({"specialist": weak, "harness": strong}, strategy).run(
            RunRequest("write f returning 2", "specialist", "harness")
        )
        return result, weak, strong

    def test_harness_receives_rejected_answer_and_verifier_feedback(self):
        seen = []

        def verify(task, answer):
            seen.append((task, answer))
            if answer == "def f(): return 1":
                return VerifierVerdict(VerifierOutcome.REJECT, "assert f() == 2 failed: got 1")
            return VerifierOutcome.ACCEPT

        result, weak, strong = self.run_pair(gated(verify))
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "def f(): return 2")
        self.assertEqual(weak.prompts, ["write f returning 2"])
        prompt = strong.prompts[0]
        self.assertTrue(prompt.startswith("write f returning 2"))
        self.assertIn("Verifier outcome: reject", prompt)
        self.assertIn("assert f() == 2 failed: got 1", prompt)
        self.assertIn("def f(): return 1", prompt)
        # The verifier always judges against the original task, not the repair prompt.
        self.assertEqual([task for task, _ in seen], ["write f returning 2"] * 2)
        decision = [event for event in result.trace if event.event == "decision"][1]
        self.assertIn("with the escalation prompt", decision.reason)

    def test_inconclusive_without_feedback_still_passes_the_rejected_answer(self):
        outcomes = iter([VerifierOutcome.INCONCLUSIVE, VerifierOutcome.ACCEPT])
        result, _, strong = self.run_pair(gated(lambda task, answer: next(outcomes)))
        self.assertEqual(result.status, "success")
        self.assertIn("Verifier outcome: inconclusive", strong.prompts[0])
        self.assertIn("Verifier feedback: none provided", strong.prompts[0])
        self.assertIn("def f(): return 1", strong.prompts[0])

    def test_escalation_prompt_none_sends_the_bare_task(self):
        outcomes = iter([VerifierOutcome.REJECT, VerifierOutcome.ACCEPT])
        result, _, strong = self.run_pair(
            gated(lambda task, answer: next(outcomes), escalation_prompt=None)
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(strong.prompts, ["write f returning 2"])

    def test_custom_escalation_prompt_is_used(self):
        outcomes = iter([VerifierVerdict("reject", "off by one"), VerifierOutcome.ACCEPT])
        result, _, strong = self.run_pair(gated(
            lambda task, answer: next(outcomes),
            escalation_prompt=lambda task, answer, outcome, feedback: f"FIX[{outcome.value}|{feedback}]: {answer}",
        ))
        self.assertEqual(result.status, "success")
        self.assertEqual(strong.prompts, ["FIX[reject|off by one]: def f(): return 1"])

    def test_verdict_with_invalid_outcome_fails_closed(self):
        result, _, strong = self.run_pair(gated(lambda task, answer: VerifierVerdict("maybe", "x")))
        self.assertEqual(result.status, "aborted")
        self.assertEqual(strong.prompts, [])

    def test_same_model_as_specialist_and_harness_is_refused_before_any_call(self):
        model = RecordingModel("m", ["unused"])
        result = CascadeEngine({"m": model}, gated(lambda task, answer: VerifierOutcome.ACCEPT)).run(
            RunRequest("task", "m", "m")
        )
        self.assertEqual(result.status, "aborted")
        self.assertEqual(result.reason, "specialist and harness must be different models")
        self.assertEqual(model.prompts, [])


class WeakFirstSharedCoreTests(unittest.TestCase):
    def test_weak_first_keeps_truthy_accept_bare_task_and_same_model_ids(self):
        model = RecordingModel("m", ["first", "second"])
        result = CascadeEngine({"m": model}, WeakFirstStrategy(lambda t, a: "yes" if a == "second" else "")).run(
            RunRequest("task", "m", "m")
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "second")
        self.assertEqual(model.prompts, ["task", "task"])
        self.assertEqual(result.reason, "verifier accepted the latest answer")

    def test_weak_first_slow_verifier_escalates_with_the_bare_task(self):
        weak = RecordingModel("weak", ["w"])
        strong = RecordingModel("strong", ["s"])

        def verify(task, answer):
            if answer == "w":
                time.sleep(0.3)
            return True

        result = CascadeEngine({"weak": weak, "strong": strong}, WeakFirstStrategy(verify)).run(
            RunRequest("task", "weak", "strong", call_timeout_ms=50.0)
        )
        self.assertEqual(result.status, "success")
        self.assertEqual(result.final_answer, "s")
        self.assertEqual(strong.prompts, ["task"])
        decision = [event for event in result.trace if event.event == "decision"][1]
        self.assertIn("weak answer not verified (inconclusive (verifier exceeded the per-call timeout))",
                      decision.reason)


if __name__ == "__main__":
    unittest.main()
