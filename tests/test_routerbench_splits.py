import unittest
import numpy as np
import pandas as pd
from benchmark.routerbench import RouterBenchPreflightError, split_indices, unwrap_response, _usable_candidate_answer

class RouterBenchSplitTests(unittest.TestCase):
    def test_split_is_deterministic_and_disjoint(self):
        groups = np.array(["a"] * 100 + ["b"] * 80 + ["c"] * 40)
        prompts = [f"prompt-{i}" for i in range(len(groups))]
        first, first_meta = split_indices(groups, prompts)
        second, second_meta = split_indices(groups, prompts)
        for name in ("train", "validation", "test"):
            np.testing.assert_array_equal(first[name], second[name])
        self.assertEqual(first_meta, second_meta)
        combined = np.concatenate([first["train"], first["validation"], first["test"]])
        self.assertEqual(len(set(combined.tolist())), len(groups))
        self.assertEqual(set(combined.tolist()), set(range(len(groups))))

    def test_duplicate_prompts_are_co_located_and_ties_prefer_test(self):
        groups = np.array(["single-group", "single-group"])
        splits, diagnostics = split_indices(groups, ["same prompt", "same prompt"])
        self.assertEqual(len(splits["test"]), 2)
        self.assertEqual(len(splits["train"]), 0)
        self.assertEqual(diagnostics["prompt_groups_reassigned"], 1)
        self.assertEqual(diagnostics["rows_reassigned"], 1)

    def test_unwraps_routerbench_serialized_turn_lists(self):
        self.assertEqual(unwrap_response("['first', 'second']"), "first\n\nsecond")
        self.assertEqual(unwrap_response(["first", "second"]), "first\n\nsecond")
        self.assertEqual(unwrap_response(float("nan")), "nan")

    def test_candidate_answer_quality_gate_rejects_empty_and_missing_placeholders(self):
        for answer in ("", "   ", "nan", "None", "<missing>"):
            self.assertFalse(_usable_candidate_answer(answer), answer)
        self.assertTrue(_usable_candidate_answer("A recorded answer"))

    def test_rejects_missing_candidate_schema(self):
        frame = pd.DataFrame({"prompt": ["q"], "eval_name": ["task"]})
        with self.assertRaisesRegex(RouterBenchPreflightError, "missing required columns"):
            from benchmark.routerbench import prepare_rows
            prepare_rows(frame)

if __name__ == "__main__":
    unittest.main()
