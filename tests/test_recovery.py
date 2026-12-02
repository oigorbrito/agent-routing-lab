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
    SAFE = dict(base_text="a\nb\n", agent_text="A\nb\n", current_text="a\nB\n")
    CONFLICT = dict(base_text="a\n", agent_text="x\n", current_text="y\n")


    def _decide(self, **kwargs):
        from harness.compensation import CompensationRequest, decide_compensation
        return decide_compensation(CompensationRequest(**kwargs))

    def test_r0_is_never_automatically_compensated(self):
        decision = self._decide(
            operation_id="send-message", reversibility_class="R0",
            explicit_authorization=True, external_effect_reference="message-123",
        )
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.action, "manual_reconciliation")
        self.assertTrue(decision.unresolved_external_effect)

    def test_r1_requires_registered_distinct_compensator_and_authorization(self):
        from harness.compensation import MergeInputs  # noqa: F401  (import check)
        registry = {"comp-1": "r1"}
        no_auth = self._decide(operation_id="r1", reversibility_class="R1",
                               compensator_id="comp-1", compensator_registry=registry)
        no_compensator = self._decide(operation_id="r1", reversibility_class="R1",
                                      explicit_authorization=True)
        allowed = self._decide(operation_id="r1", reversibility_class="R1",
                               explicit_authorization=True, compensator_id="comp-1",
                               compensator_registry=registry)
        self.assertEqual(no_auth.reason, "explicit_authorization_required")
        self.assertEqual(no_compensator.reason, "no_verified_compensator")
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.action, "invoke_compensator")

    def test_r1_rejects_unregistered_or_mismatched_compensator(self):
        unregistered = self._decide(operation_id="r1", reversibility_class="R1",
                                    explicit_authorization=True, compensator_id="comp-x")
        wrong_target = self._decide(operation_id="r1", reversibility_class="R1",
                                    explicit_authorization=True, compensator_id="comp-1",
                                    compensator_registry={"comp-1": "other-op"})
        self.assertEqual(unregistered.reason, "compensator_not_registered_for_operation")
        self.assertEqual(wrong_target.reason, "compensator_not_registered_for_operation")
        self.assertFalse(unregistered.allowed or wrong_target.allowed)

    def test_r1_compensator_must_be_distinct_from_original_operation(self):
        decision = self._decide(operation_id="r1", reversibility_class="R1",
                                explicit_authorization=True, compensator_id="r1",
                                compensator_registry={"r1": "r1"})
        self.assertFalse(decision.allowed)
        self.assertEqual(decision.reason, "compensator_not_distinct_from_operation")

    def test_r2_derives_merge_internally_and_requires_authorization(self):
        from harness.compensation import MergeInputs
        common = dict(operation_id="r2", reversibility_class="R2",
                      base_version="v1", observed_post_write_version="v2", current_version="v3")
        self.assertEqual(
            self._decide(**common, merge_inputs=MergeInputs(**self.SAFE)).reason,
            "explicit_authorization_required",
        )
        conflict = self._decide(**common, explicit_authorization=True,
                                merge_inputs=MergeInputs(**self.CONFLICT))
        self.assertFalse(conflict.allowed)
        self.assertEqual(conflict.reason, "three_way_merge_conflict_or_unverified")
        safe = self._decide(**common, explicit_authorization=True,
                            merge_inputs=MergeInputs(**self.SAFE))
        self.assertTrue(safe.allowed)
        self.assertEqual(safe.action, "apply_three_way_merge")

    def test_r2_cannot_be_authorized_by_a_forged_merge_claim(self):
        # Only texts are accepted; there is no field through which a caller can
        # assert a merged result or a safety flag it did not compute.
        from harness.compensation import CompensationRequest
        self.assertNotIn("merge_plan", CompensationRequest.__dataclass_fields__)
        self.assertNotIn("three_way_merge_safe", CompensationRequest.__dataclass_fields__)
        with self.assertRaises(TypeError):
            self._decide(operation_id="r2", reversibility_class="R2",
                         explicit_authorization=True, merge_inputs=True,
                         base_version="v1", observed_post_write_version="v2", current_version="v3")

    def test_r2_refuses_missing_version_lineage(self):
        from harness.compensation import MergeInputs
        decision = self._decide(operation_id="r2", reversibility_class="R2",
                                explicit_authorization=True,
                                merge_inputs=MergeInputs(**self.SAFE))
        self.assertEqual(decision.reason, "missing_version_lineage")
        self.assertFalse(decision.allowed)

    def test_r2_requires_merge_inputs(self):
        decision = self._decide(operation_id="r2", reversibility_class="R2",
                                explicit_authorization=True, base_version="v1",
                                observed_post_write_version="v2", current_version="v3")
        self.assertEqual(decision.reason, "merge_evidence_required")
        self.assertFalse(decision.allowed)

    def test_r3_is_retry_only_with_verified_idempotency_scope(self):
        unsafe = self._decide(operation_id="r3", reversibility_class="R3",
                              explicit_authorization=True, idempotency_key="key-1")
        self.assertFalse(unsafe.allowed)
        self.assertEqual(unsafe.reason, "verified_idempotency_contract_and_key_required")
        safe = self._decide(operation_id="r3", reversibility_class="R3",
                            explicit_authorization=True, idempotency_key="key-1",
                            idempotency_contract_verified=True)
        self.assertTrue(safe.allowed)
        self.assertEqual(safe.action, "retry_idempotent")

    def test_unknown_class_and_invalid_inputs_fail_closed(self):
        unknown = self._decide(operation_id="x", reversibility_class="R9")
        self.assertFalse(unknown.allowed)
        self.assertEqual(unknown.reason, "unknown_reversibility_class")
        from harness.compensation import CompensationRequest, decide_compensation
        with self.assertRaises(ValueError):
            decide_compensation(CompensationRequest(operation_id="", reversibility_class="R0"))
        with self.assertRaises(ValueError):
            decide_compensation(CompensationRequest(
                operation_id="x", reversibility_class="R1", explicit_authorization=1))


if __name__ == "__main__":
    unittest.main()
