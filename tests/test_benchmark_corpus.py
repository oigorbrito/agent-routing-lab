import json
import tempfile
import unittest
from pathlib import Path

from benchmark.corpus import CorpusValidationError, validate_corpus


class BenchmarkCorpusTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.manifest = {
            "schema_version": 1,
            "dataset": {
                "repo": "withmartian/routerbench",
                "revision": "a4dcf98b60f1faf85c572ee5f20cc0069ca0501a",
                "file": "routerbench_0shot.pkl",
                "sha256": "b" * 64,
                "bytes": 99567659,
            },
            "model_pair": {"weak": "weak-model", "strong": "strong-model"},
            "split": {
                "method": "eval_name_stratified_prompt_grouped",
                "seed": 42,
                "test_fraction": 0.2,
                "validation_fraction_of_train": 0.1,
            },
            "feature_provenance": {
                "frugalgpt_scorer": {"training_split": "train", "artifact_sha256": "c" * 64},
                "lre": {
                    "training_split": "train",
                    "calibration_split": "validation",
                    "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                    "embedding_revision": "d" * 40,
                    "router_artifact_sha256": "e" * 64,
                    "verifier_artifact_sha256": "f" * 64,
                },
            },
        }
        self.rows = [
            self.row("q-train", "train", "Question train"),
            self.row("q-val", "validation", "Question validation"),
            self.row("q-test", "test", "Question test"),
        ]

    def tearDown(self):
        self.tmp.cleanup()

    @staticmethod
    def row(query_id, split, prompt):
        return {
            "query_id": query_id,
            "split": split,
            "eval_name": "unit-test",
            "prompt": prompt,
            "model_pair": {"weak": "weak-model", "strong": "strong-model"},
            "candidates": {
                "weak": {"model_id": "weak-model", "answer": "weak answer", "quality": 0.5, "cost": 0.001},
                "strong": {"model_id": "strong-model", "answer": "strong answer", "quality": 1.0, "cost": 0.02},
            },
            "decision_features": {
                "frugalgpt_scores": {"weak": 0.4, "strong": 0.9},
                "lre_embeddings": {"query": [0.1, 0.2], "weak_answer": [0.2, 0.3]},
            },
        }

    def write(self):
        manifest_path = self.root / "manifest.json"
        rows_path = self.root / "rows.jsonl"
        manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")
        rows_path.write_text("".join(json.dumps(row) + "\n" for row in self.rows), encoding="utf-8")
        return manifest_path, rows_path

    def test_valid_corpus(self):
        manifest_path, rows_path = self.write()
        result = validate_corpus(manifest_path, rows_path)
        self.assertEqual(result["rows"], 3)
        self.assertEqual(result["split_counts"], {"train": 1, "validation": 1, "test": 1})
        self.assertEqual(result["embedding_dimension"], 2)

    def test_rejects_outcome_leakage_fields_inside_decision_features(self):
        self.rows[2]["decision_features"]["ground_truth"] = "must not appear"
        with self.assertRaisesRegex(CorpusValidationError, "decision_features"):
            validate_corpus(*self.write())

    def test_rejects_empty_candidate_answer(self):
        self.rows[1]["candidates"]["weak"]["answer"] = ""
        with self.assertRaisesRegex(CorpusValidationError, "non-empty recorded response"):
            validate_corpus(*self.write())

    def test_rejects_placeholder_candidate_answer(self):
        self.rows[1]["candidates"]["strong"]["answer"] = "nan"
        with self.assertRaisesRegex(CorpusValidationError, "non-empty recorded response"):
            validate_corpus(*self.write())

    def test_rejects_duplicate_query_ids(self):
        self.rows[2]["query_id"] = self.rows[0]["query_id"]
        with self.assertRaisesRegex(CorpusValidationError, "duplicate query_id"):
            validate_corpus(*self.write())

    def test_rejects_same_prompt_across_splits(self):
        self.rows[2]["prompt"] = self.rows[0]["prompt"]
        with self.assertRaisesRegex(CorpusValidationError, "crosses splits"):
            validate_corpus(*self.write())

    def test_rejects_wrong_model_pair(self):
        self.rows[2]["model_pair"]["strong"] = "other-model"
        with self.assertRaisesRegex(CorpusValidationError, "model_pair"):
            validate_corpus(*self.write())

    def test_rejects_non_finite_or_out_of_range_score(self):
        self.rows[1]["decision_features"]["frugalgpt_scores"]["weak"] = 1.5
        with self.assertRaisesRegex(CorpusValidationError, "probabilities"):
            validate_corpus(*self.write())

    def test_rejects_embedding_dimension_drift(self):
        self.rows[1]["decision_features"]["lre_embeddings"]["weak_answer"] = [0.1]
        with self.assertRaisesRegex(CorpusValidationError, "dimensions differ"):
            validate_corpus(*self.write())

    def test_rejects_test_data_used_for_scorer_training(self):
        self.manifest["feature_provenance"]["frugalgpt_scorer"]["training_split"] = "train+test"
        with self.assertRaisesRegex(CorpusValidationError, "training_split=train"):
            validate_corpus(*self.write())


if __name__ == "__main__":
    unittest.main()
