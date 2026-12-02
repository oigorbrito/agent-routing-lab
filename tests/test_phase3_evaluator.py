"""Offline synthetic tests for the fail-closed Phase 3 evaluator."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmark.phase3_evaluator import EvaluationInputError, evaluate_held_out
from benchmark.phase2_inputs import EXPECTED_DATASET, EXPECTED_MODEL_PAIR


class Phase3EvaluatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.artifacts = self.root / "artifacts"
        self.artifacts.mkdir()
        self.train_manifest_sha = "a" * 64
        (self.artifacts / "provenance.json").write_text(json.dumps({
            "input": {"manifest_sha256": self.train_manifest_sha}
        }), encoding="utf-8")
        self.test_dir = self.root / "test"
        self.test_dir.mkdir()
        self.rows = [
            self._row("q1", 0.7, 0.01, 0.95, 0.04),
            self._row("q2", 0.6, 0.01, 0.9, 0.04),
        ]
        partition = self.test_dir / "routerbench-test.jsonl"
        partition.write_text("".join(json.dumps(row) + "\n" for row in self.rows), encoding="utf-8")
        digest = hashlib.sha256(partition.read_bytes()).hexdigest()
        self.manifest_path = self.test_dir / "manifest.json"
        self.manifest = {
            "schema_version": "routerbench-test-input-v1",
            "dataset": EXPECTED_DATASET,
            "upstream_lre_commit": "0e1bf796e1d9599d33776d5ae5d9f91931df5c88",
            "model_pair": EXPECTED_MODEL_PAIR,
            "partition_scope": "test_only",
            "partition_file": {"file": partition.name, "sha256": digest, "rows": 2},
            "train_validation_manifest_sha256": self.train_manifest_sha,
            "rows": [{"query_id": row["query_id"], "source_row": row["source_row"], "eval_name": row["eval_name"]}
                     for row in self.rows],
        }
        self._write_manifest()
        self.runs = [
            {"query_id": self.rows[0]["query_id"], "status": "completed",
             "calls": [{"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 0.01}],
             "answer_model_id": EXPECTED_MODEL_PAIR["weak"]},
            {"query_id": self.rows[1]["query_id"], "status": "completed",
             "calls": [{"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 0.01},
                       {"model_id": EXPECTED_MODEL_PAIR["strong"], "actual_cost": 0.04}],
             "answer_model_id": EXPECTED_MODEL_PAIR["strong"]},
        ]

    def tearDown(self):
        self.temp.cleanup()

    def _row(self, query_id, weak_quality, weak_cost, strong_quality, strong_cost):
        source_row = 100 if query_id == "q1" else 101
        prompt = f"synthetic prompt {query_id}"
        prompt_hash = hashlib.sha256(" ".join(prompt.casefold().split()).encode("utf-8")).hexdigest()
        immutable_id = hashlib.sha256(
            f"{EXPECTED_DATASET['sha256']}:{source_row}:{prompt_hash}".encode("utf-8")
        ).hexdigest()
        return {
            "query_id": immutable_id, "source_row": source_row, "eval_name": "synthetic",
            "model_pair": EXPECTED_MODEL_PAIR, "split": "test", "prompt": prompt,
            "candidates": {
                "weak": {"model_id": EXPECTED_MODEL_PAIR["weak"], "answer": "weak", "quality": weak_quality, "cost": weak_cost},
                "strong": {"model_id": EXPECTED_MODEL_PAIR["strong"], "answer": "strong", "quality": strong_quality, "cost": strong_cost},
            },
        }

    def _write_manifest(self):
        self.manifest_path.write_text(json.dumps(self.manifest), encoding="utf-8")

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "valid", "artifact_hashes_verified": True})
    def test_aggregates_synthetic_completed_runs(self, _validator):
        result = evaluate_held_out(self.artifacts, self.manifest_path, self.runs)
        self.assertEqual(result["status"], "evaluated")
        self.assertEqual(result["rows"], 2)
        self.assertAlmostEqual(result["metrics"]["selected_candidate_reference_mean_quality"], 0.8)
        self.assertEqual(result["generated_answer_quality_status"], "not_measured_run_record_contains_no_generated_answer_or_quality_judgment")
        self.assertNotIn("mean_quality", result["metrics"])
        self.assertAlmostEqual(result["metrics"]["mean_cost"], 0.03)
        self.assertAlmostEqual(result["metrics"]["strong_model_call_rate"], 0.5)

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "invalid", "artifact_hashes_verified": False})
    def test_rejects_invalid_phase2_artifacts(self, _validator):
        with self.assertRaisesRegex(EvaluationInputError, "Phase 2 artifacts"):
            evaluate_held_out(self.artifacts, self.manifest_path, self.runs)

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "valid", "artifact_hashes_verified": True})
    def test_counts_repeated_model_calls_in_cumulative_cost(self, _validator):
        runs = [dict(item) for item in self.runs]
        runs[0]["calls"] = [
            {"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 0.012},
            {"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 0.013},
        ]
        result = evaluate_held_out(self.artifacts, self.manifest_path, runs)
        self.assertAlmostEqual(result["metrics"]["mean_cost"], 0.0375)

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "valid", "artifact_hashes_verified": True})
    def test_rejects_overflowing_cumulative_actual_cost(self, _validator):
        runs = [dict(item) for item in self.runs]
        runs[0]["calls"] = [
            {"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 1e308},
            {"model_id": EXPECTED_MODEL_PAIR["weak"], "actual_cost": 1e308},
        ]
        with self.assertRaisesRegex(EvaluationInputError, "cumulative actual cost overflowed"):
            evaluate_held_out(self.artifacts, self.manifest_path, runs)

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "valid", "artifact_hashes_verified": True})
    def test_rejects_run_records_with_missing_test_query(self, _validator):
        with self.assertRaisesRegex(EvaluationInputError, "exactly cover"):
            evaluate_held_out(self.artifacts, self.manifest_path, self.runs[:1])

    @patch("benchmark.phase3_evaluator.validate_phase2_artifacts",
           return_value={"status": "valid", "artifact_hashes_verified": True})
    def test_rejects_test_partition_hash_mismatch(self, _validator):
        partition = self.test_dir / "routerbench-test.jsonl"
        partition.write_text(partition.read_text(encoding="utf-8") + "{}\n", encoding="utf-8")
        with self.assertRaisesRegex(EvaluationInputError, "SHA-256"):
            evaluate_held_out(self.artifacts, self.manifest_path, self.runs)


if __name__ == "__main__":
    unittest.main()
