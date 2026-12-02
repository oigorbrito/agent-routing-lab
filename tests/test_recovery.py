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


if __name__ == "__main__":
    unittest.main()
