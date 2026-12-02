import json
from pathlib import Path
import tempfile
import unittest

from benchmark.phase2_inputs import TrainingInputError, validate_training_inputs
from benchmark.routerbench import write_partition_artifacts


def fixture():
    rows = [
        {"query_id": "q1", "split": "train", "prompt": "train", "candidates": {}},
        {"query_id": "q2", "split": "validation", "prompt": "validation", "candidates": {}},
        {"query_id": "q3", "split": "test", "prompt": "test", "candidates": {}},
    ]
    manifest = {
        "schema_version": "routerbench-split-manifest-v1",
        "dataset": {
            "repo": "withmartian/routerbench",
            "revision": "a4dcf98b60f1faf85c572ee5f20cc0069ca0501a",
            "file": "routerbench_0shot.pkl",
            "sha256": "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d",
            "bytes": 99_567_659,
        },
        "upstream_lre_commit": "0e1bf796e1d9599d33776d5ae5d9f91931df5c88",
        "model_pair": {
            "weak": "mistralai/mistral-7b-chat",
            "strong": "gpt-4-1106-preview",
        },
        "split": {
            "method": "fixture",
            "seed": 42,
            "validation_seed": 43,
            "validation_fraction_of_train": 0.1,
            "prompt_cross_split_duplicates": 0,
            "counts": {"train": 1, "validation": 1, "test": 1},
        },
        "rows": {
            "train": [{"query_id": "q1"}],
            "validation": [{"query_id": "q2"}],
            "test": [{"query_id": "q3"}],
        },
    }
    return rows, manifest


class Phase2InputBoundaryTests(unittest.TestCase):
    def test_writer_creates_separate_manifests_and_validator_never_needs_test_path(self):
        rows, manifest = fixture()
        with tempfile.TemporaryDirectory() as temp:
            paths = write_partition_artifacts(rows, manifest, temp)
            train_manifest = json.loads(Path(paths["train_validation_manifest_path"]).read_text())
            test_manifest = json.loads(Path(paths["test_manifest_path"]).read_text())

            self.assertEqual(train_manifest["partition_scope"], "train_validation_only")
            self.assertEqual(set(train_manifest["rows"]), {"train", "validation"})
            self.assertNotIn("test", train_manifest["partition_files"])
            self.assertEqual(test_manifest["partition_scope"], "test_only")
            self.assertEqual(test_manifest["rows"][0]["query_id"], "q3")

            result = validate_training_inputs(
                paths["train_rows_path"],
                paths["validation_rows_path"],
                paths["train_validation_manifest_path"],
            )
            self.assertEqual(result["status"], "valid")
            self.assertEqual(result["rows"], {"train": 1, "validation": 1})

    def test_validator_rejects_modified_partition_bytes(self):
        rows, manifest = fixture()
        with tempfile.TemporaryDirectory() as temp:
            paths = write_partition_artifacts(rows, manifest, temp)
            train_path = Path(paths["train_rows_path"])
            train_path.write_text(train_path.read_text() + "\n", encoding="utf-8")
            with self.assertRaisesRegex(TrainingInputError, "SHA-256"):
                validate_training_inputs(
                    train_path, paths["validation_rows_path"],
                    paths["train_validation_manifest_path"],
                )

    def test_validator_rejects_manifest_with_test_partition(self):
        rows, manifest = fixture()
        with tempfile.TemporaryDirectory() as temp:
            paths = write_partition_artifacts(rows, manifest, temp)
            manifest_path = Path(paths["train_validation_manifest_path"])
            data = json.loads(manifest_path.read_text())
            data["rows"]["test"] = [{"query_id": "q3"}]
            manifest_path.write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(TrainingInputError, "exactly train and validation"):
                validate_training_inputs(
                    paths["train_rows_path"], paths["validation_rows_path"], manifest_path
                )


if __name__ == "__main__":
    unittest.main()
