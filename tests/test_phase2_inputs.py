import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from benchmark.phase2_inputs import TrainingInputError, validate_embedding_snapshot, validate_training_inputs
from benchmark.routerbench import write_partition_artifacts


def fixture():
    dataset_sha = "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d"

    def make_row(split, prompt, source_row, eval_name):
        normalized = " ".join(prompt.casefold().split())
        prompt_hash = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
        query_id = hashlib.sha256(
            f"{dataset_sha}:{source_row}:{prompt_hash}".encode("utf-8")
        ).hexdigest()
        return {
            "query_id": query_id, "split": split, "source_row": source_row,
            "eval_name": eval_name, "prompt": prompt, "candidates": {
                "weak": {"model_id": "mistralai/mistral-7b-chat", "answer": "weak answer"},
                "strong": {"model_id": "gpt-4-1106-preview", "answer": "strong answer"},
            },
        }

    rows = [
        make_row("train", "train prompt", 1, "train-task"),
        make_row("validation", "validation prompt", 2, "validation-task"),
        make_row("test", "test prompt", 3, "test-task"),
    ]
    manifest = {
        "schema_version": "routerbench-split-manifest-v1",
        "dataset": {
            "repo": "withmartian/routerbench",
            "revision": "a4dcf98b60f1faf85c572ee5f20cc0069ca0501a",
            "file": "routerbench_0shot.pkl",
            "sha256": dataset_sha,
            "bytes": 99_567_659,
        },
        "upstream_lre_commit": "0e1bf796e1d9599d33776d5ae5d9f91931df5c88",
        "model_pair": {
            "weak": "mistralai/mistral-7b-chat",
            "strong": "gpt-4-1106-preview",
        },
        "split": {
            "method": "eval_name_stratified_prompt_grouped",
            "seed": 42,
            "validation_seed": 43,
            "validation_fraction_of_train": 0.1,
            "prompt_cross_split_duplicates": 0,
            "counts": {"train": 1, "validation": 1, "test": 1},
        },
        "rows": {
            "train": [{"query_id": rows[0]["query_id"], "source_row": 1, "eval_name": "train-task"}],
            "validation": [{"query_id": rows[1]["query_id"], "source_row": 2, "eval_name": "validation-task"}],
            "test": [{"query_id": rows[2]["query_id"], "source_row": 3, "eval_name": "test-task"}],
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
            self.assertEqual(test_manifest["rows"][0]["query_id"], rows[2]["query_id"])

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

    def test_validator_rejects_empty_or_placeholder_candidate_answer(self):
        rows, manifest = fixture()
        rows[0]["candidates"]["weak"]["answer"] = ""
        with tempfile.TemporaryDirectory() as temp:
            paths = write_partition_artifacts(rows, manifest, temp)
            with self.assertRaisesRegex(TrainingInputError, "missing/empty weak candidate answer"):
                validate_training_inputs(
                    paths["train_rows_path"], paths["validation_rows_path"],
                    paths["train_validation_manifest_path"],
                )

    def test_embedding_snapshot_manifest_is_verified(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            snapshot = root / "119db08db89d1ebea18d6ca349f22ef21052e0d5"
            (snapshot / "1_Pooling").mkdir(parents=True)
            payloads = {
                "config.json": b"{}",
                "modules.json": b"[]",
                "tokenizer.json": b"{}",
                "1_Pooling/config.json": b"{}",
                "model.safetensors": b"weights",
            }
            for name, payload in payloads.items():
                (snapshot / name).write_bytes(payload)
            files = {name: hashlib.sha256(payload).hexdigest() for name, payload in payloads.items()}
            digest = hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()
            manifest_path = root / "embedding-snapshot-manifest.json"
            manifest_path.write_text(json.dumps({
                "repo_id": "sentence-transformers/all-MiniLM-L6-v2",
                "revision": "119db08db89d1ebea18d6ca349f22ef21052e0d5",
                "files": files,
                "tree_sha256": digest,
            }))
            result = validate_embedding_snapshot(snapshot, manifest_path)
            self.assertEqual(result["tree_sha256"], digest)
            (snapshot / "model.safetensors").write_bytes(b"changed")
            with self.assertRaisesRegex(TrainingInputError, "do not match"):
                validate_embedding_snapshot(snapshot, manifest_path)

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
