import unittest

from harness.recovery import three_way_merge_text


class ThreeWayRecoveryTests(unittest.TestCase):
    def test_merges_independent_agent_and_human_edits(self):
        plan = three_way_merge_text(
            base_text="alpha\nbeta\ngamma\n",
            agent_text="ALPHA\nbeta\ngamma\n",
            current_text="alpha\nbeta\nGAMMA\n",
        )
        self.assertTrue(plan.safe_to_apply)
        self.assertEqual(plan.status, "merged")
        self.assertEqual(plan.merged_text, "ALPHA\nbeta\nGAMMA\n")
        self.assertEqual(plan.conflicts, ())

    def test_preserves_preexisting_dirty_workspace_when_agent_did_not_change_file(self):
        dirty = "alpha\nlocal uncommitted edit\n"
        plan = three_way_merge_text(
            base_text="alpha\nbeta\n",
            agent_text="alpha\nbeta\n",
            current_text=dirty,
        )
        self.assertEqual(plan.status, "current_preserved")
        self.assertEqual(plan.merged_text, dirty)

    def test_agent_change_is_proposed_when_current_still_matches_base(self):
        plan = three_way_merge_text(
            base_text="before\n",
            agent_text="after\n",
            current_text="before\n",
        )
        self.assertEqual(plan.status, "agent_change_only")
        self.assertEqual(plan.merged_text, "after\n")

    def test_conflicting_edits_fail_closed_without_merged_content(self):
        plan = three_way_merge_text(
            base_text="alpha\nbeta\n",
            agent_text="agent version\nbeta\n",
            current_text="human version\nbeta\n",
        )
        self.assertEqual(plan.status, "conflict")
        self.assertFalse(plan.safe_to_apply)
        self.assertIsNone(plan.merged_text)
        self.assertEqual(plan.conflicts[0].reason, "overlapping_non_identical_edits")

    def test_identical_concurrent_edits_are_deduplicated(self):
        plan = three_way_merge_text(
            base_text="alpha\nbeta\n",
            agent_text="ALPHA\nbeta\n",
            current_text="ALPHA\nbeta\n",
        )
        self.assertEqual(plan.status, "unchanged_or_identical")
        self.assertEqual(plan.merged_text, "ALPHA\nbeta\n")

    def test_insert_at_replacement_boundary_is_conservatively_rejected(self):
        plan = three_way_merge_text(
            base_text="one\ntwo\nthree\n",
            agent_text="ONE\ntwo\nthree\n",
            current_text="one\ninserted\ntwo\nthree\n",
        )
        self.assertEqual(plan.status, "conflict")
        self.assertIsNone(plan.merged_text)

    def test_rejects_non_text_inputs(self):
        with self.assertRaises(TypeError):
            three_way_merge_text(
                base_text="base",
                agent_text="agent",
                current_text=None,
            )




class ReversibilityAwareCompensationTests(unittest.TestCase):
    @staticmethod
    def _safe_plan():
        from harness.recovery import three_way_merge_text
        return three_way_merge_text(base_text="a\nb\n", agent_text="A\nb\n", current_text="a\nB\n")

    @staticmethod
    def _conflict_plan():
        from harness.recovery import three_way_merge_text
        return three_way_merge_text(base_text="a\n", agent_text="x\n", current_text="y\n")

    def test_r0_is_never_automatically_compensated(self):
        from harness.compensation import CompensationRequest, decide_compensation
        decision = decide_compensation(CompensationRequest(
            operation_id="send-message", reversibility_class="R0",
            explicit_authorization=True, external_effect_reference="message-123",
        ))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.action, "manual_reconciliation")
        self.assertTrue(decision.unresolved_external_effect)

    def test_r1_requires_compensator_and_explicit_authorization(self):
        from harness.compensation import CompensationRequest, decide_compensation
        no_auth = decide_compensation(CompensationRequest(
            operation_id="r1", reversibility_class="R1", compensator_id="comp-1",
        ))
        no_compensator = decide_compensation(CompensationRequest(
            operation_id="r1", reversibility_class="R1", explicit_authorization=True,
        ))
        allowed = decide_compensation(CompensationRequest(
            operation_id="r1", reversibility_class="R1",
            explicit_authorization=True, compensator_id="comp-1",
        ))
        self.assertEqual(no_auth.reason, "explicit_authorization_required")
        self.assertEqual(no_compensator.reason, "no_verified_compensator")
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.action, "invoke_compensator")

    def test_r2_requires_lineage_conflict_free_merge_and_authorization(self):
        from harness.compensation import CompensationRequest, decide_compensation
        common = dict(
            operation_id="r2", reversibility_class="R2",
            base_version="v1", observed_post_write_version="v2",
            current_version="v3", merge_plan=self._safe_plan(),
        )
        self.assertEqual(
            decide_compensation(CompensationRequest(**common)).reason,
            "explicit_authorization_required",
        )
        conflict = decide_compensation(CompensationRequest(
            **{**common, "explicit_authorization": True, "merge_plan": self._conflict_plan()}
        ))
        self.assertFalse(conflict.allowed)
        self.assertEqual(conflict.reason, "three_way_merge_conflict_or_unverified")
        safe = decide_compensation(CompensationRequest(
            **{**common, "explicit_authorization": True}
        ))
        self.assertTrue(safe.allowed)
        self.assertEqual(safe.action, "apply_three_way_merge")

    def test_r2_refuses_missing_version_lineage(self):
        from harness.compensation import CompensationRequest, decide_compensation
        decision = decide_compensation(CompensationRequest(
            operation_id="r2", reversibility_class="R2",
            explicit_authorization=True, merge_plan=self._safe_plan(),
        ))
        self.assertEqual(decision.reason, "missing_version_lineage")
        self.assertFalse(decision.allowed)

    def test_r3_is_retry_only_with_verified_idempotency_scope(self):
        from harness.compensation import CompensationRequest, decide_compensation
        unsafe = decide_compensation(CompensationRequest(
            operation_id="r3", reversibility_class="R3",
            explicit_authorization=True, idempotency_key="key-1",
        ))
        self.assertFalse(unsafe.allowed)
        self.assertEqual(
            unsafe.reason, "verified_idempotency_contract_and_key_required"
        )
        safe = decide_compensation(CompensationRequest(
            operation_id="r3", reversibility_class="R3",
            explicit_authorization=True, idempotency_key="key-1",
            idempotency_contract_verified=True,
        ))
        self.assertTrue(safe.allowed)
        self.assertEqual(safe.action, "retry_idempotent")

    def test_r1_compensator_must_be_distinct_from_original_operation(self):
        from harness.compensation import CompensationRequest, decide_compensation
        decision = decide_compensation(CompensationRequest(
            operation_id="r1", reversibility_class="R1",
            explicit_authorization=True, compensator_id="r1",
        ))
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "compensator_not_distinct_from_operation")

    def test_r2_requires_merge_evidence_not_a_boolean_claim(self):
        from harness.compensation import CompensationRequest, decide_compensation
        missing = decide_compensation(CompensationRequest(
            operation_id="r2", reversibility_class="R2", explicit_authorization=True,
            base_version="v1", observed_post_write_version="v2", current_version="v3",
        ))
        self.assertFalse(missing.allowed)
        self.assertEqual(missing.reason, "merge_evidence_required")
        with self.assertRaises(TypeError):
            decide_compensation(CompensationRequest(
                operation_id="r2", reversibility_class="R2", explicit_authorization=True,
                base_version="v1", observed_post_write_version="v2", current_version="v3",
                merge_plan=True,
            ))

    def test_unknown_class_and_invalid_inputs_fail_closed(self):
        from harness.compensation import CompensationRequest, decide_compensation
        unknown = decide_compensation(CompensationRequest(
            operation_id="x", reversibility_class="R9",
        ))
        self.assertFalse(unknown.allowed)
        self.assertEqual(unknown.reason, "unknown_reversibility_class")
        with self.assertRaises(ValueError):
            decide_compensation(CompensationRequest(
                operation_id="", reversibility_class="R0",
            ))
        with self.assertRaises(ValueError):
            decide_compensation(CompensationRequest(
                operation_id="x", reversibility_class="R1",
                explicit_authorization=1,
            ))


    def test_missing_current_version_after_post_write_checkpoint_fails_closed(self):
        from harness.transaction_journal import (
            TransactionObservation, assess_transaction_observation,
        )
        result = assess_transaction_observation(TransactionObservation(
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
            operation_id="op-6", expected_actor="agent-a",
            events=("write_applied", "intent_recorded"), write_observed=True,
            observed_actor="agent-a",
        ))
        missing_write = assess_transaction_observation(TransactionObservation(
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
            operation_id="op-9", expected_actor="agent-a",
            events=("intent_recorded", "magic_event"),
        ))
        self.assertEqual(result.disposition, "refuse")
        self.assertFalse(result.safe_to_resume)


if __name__ == "__main__":
    unittest.main()
