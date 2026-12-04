import unittest

from harness.handoff import (
    AcceptanceCriterion,
    Evidence,
    HandoffContract,
    Premise,
    ValidationRecord,
    validate_handoff,
)


def valid_contract(**overrides):
    values = dict(
        objective="Review the requested change",
        expected_output="A verified implementation report",
        authorized_paths=("harness/", "tests/"),
        out_of_scope=("deployment/",),
        constraints=("No external provider calls",),
        tool_limits=("Offline tests only",),
        premises=(Premise("P1", "Target module exists", (
            Evidence("E1", "repository:file", "The module is present"),
        )),),
        actions_taken=("Inspected current implementation",),
        artifacts=("commit:abc123",),
        validations=(ValidationRecord("python -m unittest", "passed", "CI run 123"),),
        acceptance_criteria=(AcceptanceCriterion("A1", "Tests pass", True, "CI run 123"),),
        status="accepted",
        reason="All acceptance criteria are satisfied",
    )
    values.update(overrides)
    return HandoffContract(**values)


class HandoffContractTests(unittest.TestCase):
    def test_valid_evidence_backed_handoff_is_accepted(self):
        decision = validate_handoff(valid_contract())
        self.assertTrue(decision.accepted)
        self.assertEqual(decision.status, "accepted")
        self.assertEqual(decision.errors, ())

    def test_missing_premise_evidence_blocks_acceptance(self):
        contract = valid_contract(premises=(Premise("P1", "A material premise", ()),))
        decision = validate_handoff(contract)
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.status, "blocked")
        self.assertTrue(any("no evidence" in error for error in decision.errors))

    def test_refuting_evidence_blocks_acceptance(self):
        premise = Premise("P1", "A material premise", (
            Evidence("E1", "source", "Contradictory fact", "refutes"),
        ))
        decision = validate_handoff(valid_contract(premises=(premise,)))
        self.assertFalse(decision.accepted)
        self.assertTrue(any("not fully supported" in error for error in decision.errors))

    def test_failed_validation_cannot_be_marked_accepted(self):
        decision = validate_handoff(valid_contract(
            validations=(ValidationRecord("test command", "failed", "CI run 123"),)
        ))
        self.assertFalse(decision.accepted)
        self.assertTrue(any("did not pass" in error for error in decision.errors))

    def test_unmet_or_unevidenced_criterion_blocks_acceptance(self):
        decision = validate_handoff(valid_contract(
            acceptance_criteria=(AcceptanceCriterion("A1", "Tests pass", False, ""),)
        ))
        self.assertFalse(decision.accepted)
        self.assertTrue(any("unmet or unevidenced" in error for error in decision.errors))

    def test_unsafe_and_out_of_scope_paths_are_explicit_fields(self):
        decision = validate_handoff(valid_contract(
            authorized_paths=("../secrets/",)
        ))
        self.assertFalse(decision.accepted)
        self.assertTrue(any("unsafe repository path" in error for error in decision.errors))

    def test_unknown_schema_version_is_rejected(self):
        decision = validate_handoff(valid_contract(schema_version="2.0"))
        self.assertFalse(decision.accepted)
        self.assertTrue(any("unsupported schema_version" in error for error in decision.errors))

    def test_non_accepted_status_is_not_silently_promoted(self):
        decision = validate_handoff(valid_contract(status="inconclusive", reason="Evidence incomplete"))
        self.assertFalse(decision.accepted)
        self.assertEqual(decision.status, "inconclusive")


if __name__ == "__main__":
    unittest.main()
