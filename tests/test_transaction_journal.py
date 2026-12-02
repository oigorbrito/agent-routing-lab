"""Synthetic-fixture tests for the transaction interruption classifier."""
import unittest


class TransactionEvidenceEdgeTests(unittest.TestCase):
    def test_missing_current_version_after_post_write_checkpoint_fails_closed(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-10", expected_actor="agent-a",
            events=("intent_recorded", "write_applied"),
            write_observed=True, observed_actor="agent-a",
            expected_post_write_version="v2", current_version=None,
        ))
        self.assertEqual(result.disposition, "ownership_conflict")
        self.assertFalse(result.safe_to_resume)

    def test_delegated_owner_flags_must_be_real_booleans(self):
        from harness.transaction_journal import (
            DelegatedWrite, TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-11", expected_actor="parent",
            delegated_writes=(
                DelegatedWrite("child.txt", "subagent-1", 1, True),
            ),
        ))
        self.assertEqual(result.disposition, "delegated_work_unverified")
        self.assertEqual(result.unresolved_resources, ("child.txt",))


class TransactionJournalBoundaryTests(unittest.TestCase):
    def test_write_between_filesystem_and_journal_is_uncertain_not_committed(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-1", expected_actor="agent-a",
            events=("intent_recorded",), write_observed=True,
            observed_actor="agent-a", external_effect_reference="remote-42",
        ))
        self.assertEqual(result.disposition, "interrupted_uncertain")
        self.assertFalse(result.safe_to_resume)
        self.assertTrue(result.requires_reconciliation)
        self.assertTrue(result.unresolved_external_effect)

    def test_human_change_after_recorded_write_blocks_resume(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-2", expected_actor="agent-a",
            events=("intent_recorded", "write_applied", "effect_registered"),
            write_observed=True, observed_actor="agent-a",
            expected_post_write_version="v2", current_version="v3",
        ))
        self.assertEqual(result.disposition, "ownership_conflict")
        self.assertFalse(result.safe_to_resume)
        self.assertEqual(
            result.reason, "resource_changed_after_recorded_post_write_version"
        )

    def test_writer_identity_mismatch_is_not_reconciled_automatically(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-3", expected_actor="agent-a",
            events=("intent_recorded", "write_applied"),
            write_observed=True, observed_actor="human",
        ))
        self.assertEqual(result.disposition, "ownership_conflict")
        self.assertTrue(result.requires_reconciliation)

    def test_delegated_write_requires_verified_owner_and_registration(self):
        from harness.transaction_journal import (
            DelegatedWrite, TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-4", expected_actor="parent",
            delegated_writes=(
                DelegatedWrite("child.txt", "subagent-1", False, False),
            ),
        ))
        self.assertEqual(result.disposition, "delegated_work_unverified")
        self.assertEqual(result.unresolved_resources, ("child.txt",))
        self.assertFalse(result.safe_to_resume)

    def test_registered_delegated_write_can_pass_ownership_gate(self):
        from harness.transaction_journal import (
            DelegatedWrite, TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-5", expected_actor="parent",
            delegated_writes=(
                DelegatedWrite("child.txt", "subagent-1", True, True),
            ),
        ))
        self.assertEqual(result.disposition, "pending")
        self.assertTrue(result.safe_to_resume)

    def test_journal_order_and_missing_write_are_rejected(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        out_of_order = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-6", expected_actor="agent-a",
            events=("write_applied", "intent_recorded"), write_observed=True,
            observed_actor="agent-a",
        ))
        missing_write = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-7", expected_actor="agent-a",
            events=("intent_recorded", "write_applied"), write_observed=False,
        ))
        self.assertEqual(out_of_order.disposition, "journal_inconsistent")
        self.assertEqual(missing_write.disposition, "journal_inconsistent")

    def test_complete_journal_requires_observed_write(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-8", expected_actor="agent-a",
            events=("intent_recorded", "write_applied", "effect_registered", "committed"),
            write_observed=True, observed_actor="agent-a",
            expected_post_write_version="v2", current_version="v2",
        ))
        self.assertEqual(result.disposition, "committed")
        self.assertFalse(result.requires_reconciliation)
        self.assertFalse(result.safe_to_resume)

    def test_unknown_event_fails_closed(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
            observation_complete=True,
            operation_id="op-9", expected_actor="agent-a",
            events=("intent_recorded", "magic_event"),
        ))
        self.assertEqual(result.disposition, "refuse")
        self.assertFalse(result.safe_to_resume)


class ObservationAttestationTests(unittest.TestCase):
    def test_unattested_empty_observation_is_refused_not_resumable(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        # Looks like 'nothing happened', but the caller has not attested completeness.
        result = assess_transaction_observation(TransactionObservation(
            operation_id="op-attest", expected_actor="agent-a",
        ))
        self.assertEqual(result.disposition, "refuse")
        self.assertFalse(result.safe_to_resume)
        self.assertTrue(result.requires_reconciliation)
        self.assertEqual(result.reason, "observation_not_attested_complete")

    def test_attestation_flag_must_be_real_boolean(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        with self.assertRaises(ValueError):
            assess_transaction_observation(TransactionObservation(
                operation_id="op-attest-2", expected_actor="agent-a",
                observation_complete=1,
            ))


if __name__ == "__main__":
    unittest.main()
