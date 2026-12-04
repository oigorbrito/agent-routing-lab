import unittest

from cascade import (
    CascadeEngine,
    RunRequest,
    VerifierGatedSpecialistStrategy,
    VerifierOutcome,
)
from cascade.testing import FakeModel


class VerifierGatedSpecialistTests(unittest.TestCase):
    def run_case(self, weak_output, strong_output, outcomes):
        weak = FakeModel("specialist", [weak_output], estimated_cost=0.01)
        strong = FakeModel("harness", [strong_output], estimated_cost=0.10)
        sequence = iter(outcomes)
        strategy = VerifierGatedSpecialistStrategy(
            lambda task, answer: next(sequence),
            harness_tool_use_capable=True,
            tool_use_evidence="fixture:tool-use-qualification-v1",
        )
        result = CascadeEngine({"specialist": weak, "harness": strong}, strategy).run(
            RunRequest("solve task", "specialist", "harness", request_id="fixture")
        )
        return result, weak, strong

    def test_accept_returns_specialist_without_escalation(self):
        result, weak, strong = self.run_case(
            "specialist answer", "unused", [VerifierOutcome.ACCEPT]
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "specialist answer")
        self.assertEqual([call.model_id for call in result.calls], ["specialist"])
        self.assertEqual(strong.calls, 0)

    def test_reject_escalates_to_harness_and_accepts_verified_result(self):
        result, weak, strong = self.run_case(
            "weak answer", "harness answer",
            [VerifierOutcome.REJECT, VerifierOutcome.ACCEPT],
        )
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.final_answer, "harness answer")
        self.assertEqual([call.model_id for call in result.calls], ["specialist", "harness"])

    def test_inconclusive_escalates_to_harness(self):
        result, _, strong = self.run_case(
            "uncertain answer", "verified answer",
            [VerifierOutcome.INCONCLUSIVE, VerifierOutcome.ACCEPT],
        )
        self.assertEqual(result.status, "completed")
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


if __name__ == "__main__":
    unittest.main()
