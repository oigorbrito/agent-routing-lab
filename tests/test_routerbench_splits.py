import unittest
import numpy as np
import pandas as pd
from benchmark.routerbench import RouterBenchPreflightError, split_indices, unwrap_response

class RouterBenchSplitTests(unittest.TestCase):
    def test_split_is_deterministic_and_disjoint(self):
        groups = np.array(["a"] * 100 + ["b"] * 80 + ["c"] * 40)
        first, second = split_indices(groups), split_indices(groups)
        for name in ("train", "validation", "test"):
            np.testing.assert_array_equal(first[name], second[name])
        combined = np.concatenate([first["train"], first["validation"], first["test"]])
        self.assertEqual(len(set(combined.tolist())), len(groups))
        self.assertEqual(set(combined.tolist()), set(range(len(groups))))

    def test_unwraps_routerbench_serialized_turn_lists(self):
        self.assertEqual(unwrap_response("['first', 'second']"), "first\n\nsecond")
        self.assertEqual(unwrap_response(["first", "second"]), "first\n\nsecond")
        self.assertEqual(unwrap_response(float("nan")), "nan")

    def test_rejects_missing_candidate_schema(self):
        frame = pd.DataFrame({"prompt": ["q"], "eval_name": ["task"]})
        with self.assertRaisesRegex(RouterBenchPreflightError, "missing required columns"):
            from benchmark.routerbench import prepare_rows
            prepare_rows(frame)

if __name__ == "__main__":
    unittest.main()
