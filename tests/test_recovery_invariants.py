"""Invariant tests for the three-way merge primitive: dirty-state preservation and
seeded, deterministic edit combinations. Synthetic fixtures only."""
import unittest

from harness.recovery import three_way_merge_text


class ThreeWayInvariantTests(unittest.TestCase):
    def test_dirty_edit_on_other_line_survives_agent_change(self):
        # Gate B: pre-existing uncommitted work must be preserved byte-for-byte.
        plan = three_way_merge_text(
            base_text="a\nb\nc\n",
            agent_text="a\nB\nc\n",
            current_text="a\nb\nlocal dirty\n",
        )
        self.assertEqual(plan.status, "merged")
        self.assertEqual(plan.merged_text, "a\nB\nlocal dirty\n")

    def test_agent_deletion_adjacent_to_human_edit_fails_closed(self):
        plan = three_way_merge_text(
            base_text="a\nb\nc\n",
            agent_text="a\nc\n",
            current_text="a\nB\nc\n",
        )
        self.assertEqual(plan.status, "conflict")
        self.assertIsNone(plan.merged_text)

    def test_crlf_line_endings_are_preserved_in_merge(self):
        plan = three_way_merge_text(
            base_text="a\r\nb\r\nc\r\n",
            agent_text="a\r\nB\r\nc\r\n",
            current_text="A\r\nb\r\nc\r\n",
        )
        self.assertEqual(plan.status, "merged")
        self.assertEqual(plan.merged_text, "A\r\nB\r\nc\r\n")

    def test_concurrent_creation_from_empty_base_fails_closed(self):
        plan = three_way_merge_text(base_text="", agent_text="agent\n", current_text="human\n")
        self.assertEqual(plan.status, "conflict")
        self.assertIsNone(plan.merged_text)

    def test_append_by_agent_and_edit_at_top_by_human_both_apply(self):
        plan = three_way_merge_text(
            base_text="a\nb\n",
            agent_text="a\nb\nc\n",
            current_text="A\nb\n",
        )
        self.assertEqual(plan.status, "merged")
        self.assertEqual(plan.merged_text, "A\nb\nc\n")

    def test_seeded_disjoint_line_edits_always_merge_per_line(self):
        # Invariant over deterministic cases: disjoint line replacements from the
        # agent and the human combine line-by-line, and no edit is lost.
        import random

        for seed in range(50):
            rng = random.Random(seed)
            base_lines = [f"line {i}" for i in range(30)]
            touched = rng.sample(range(30), 12)
            agent_set, human_set = set(touched[:6]), set(touched[6:])
            agent_lines = [f"AGENT {i}" if i in agent_set else line for i, line in enumerate(base_lines)]
            human_lines = [f"HUMAN {i}" if i in human_set else line for i, line in enumerate(base_lines)]
            expected = [
                f"AGENT {i}" if i in agent_set else f"HUMAN {i}" if i in human_set else line
                for i, line in enumerate(base_lines)
            ]
            plan = three_way_merge_text(
                base_text="\n".join(base_lines) + "\n",
                agent_text="\n".join(agent_lines) + "\n",
                current_text="\n".join(human_lines) + "\n",
            )
            self.assertEqual(plan.status, "merged", msg=f"seed={seed}")
            self.assertEqual(plan.merged_text, "\n".join(expected) + "\n", msg=f"seed={seed}")

    def test_seeded_same_line_conflicts_never_produce_merged_text(self):
        import random

        for seed in range(50):
            rng = random.Random(seed)
            base_lines = [f"line {i}" for i in range(10)]
            index = rng.randrange(10)
            agent_lines = list(base_lines)
            human_lines = list(base_lines)
            agent_lines[index] = f"AGENT {seed}"
            human_lines[index] = f"HUMAN {seed}"
            plan = three_way_merge_text(
                base_text="\n".join(base_lines) + "\n",
                agent_text="\n".join(agent_lines) + "\n",
                current_text="\n".join(human_lines) + "\n",
            )
            self.assertEqual(plan.status, "conflict", msg=f"seed={seed}")
            self.assertIsNone(plan.merged_text, msg=f"seed={seed}")

if __name__ == "__main__":
    unittest.main()
