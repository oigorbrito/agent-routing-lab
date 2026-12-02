"""Unit tests for the fail-closed Phase 2 artifact output gate."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from benchmark.phase2_artifacts import ArtifactValidationError, validate_phase2_artifacts
from benchmark.phase2_inputs import (
    EXPECTED_DATASET, EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION,
    EXPECTED_LRE_COMMIT, EXPECTED_MODEL_PAIR,
)

FRUGAL = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class Phase2ArtifactGateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self._write("lre-router/config.json", {
            "kind": "mf-router", "weak_model": EXPECTED_MODEL_PAIR["weak"],
            "strong_model": EXPECTED_MODEL_PAIR["strong"], "embed_model_id": EXPECTED_EMBED_MODEL_ID,
            "embed_model_revision": EXPECTED_EMBED_REVISION, "train_validation_manifest_sha256": "a" * 64,
            "train_partition_sha256": "d" * 64, "validation_partition_sha256": "e" * 64,
            "seed": 42, "quality_retention_target": 0.95,
            "split": {"train": 10, "val": 2}, "alpha_default": 0.5,
        })
        self._write("lre-router/weights.npz", b"router weights")
        self._write("lre-verifier/config.json", {
            "kind": "cascade-verifier", "weak_model": EXPECTED_MODEL_PAIR["weak"],
            "strong_model": EXPECTED_MODEL_PAIR["strong"], "embed_model_id": EXPECTED_EMBED_MODEL_ID,
            "embed_model_revision": EXPECTED_EMBED_REVISION, "train_validation_manifest_sha256": "a" * 64,
            "train_partition_sha256": "d" * 64, "validation_partition_sha256": "e" * 64,
            "seed": 42, "quality_retention_target": 0.95,
            "split": {"train": 10, "val": 2}, "tau_default": 0.4, "alpha_cascade_default": 0.6,
        })
        self._write("lre-verifier/weights.npz", b"verifier weights")
        self._write("frugalgpt-scorers/candidate-0/model.bin", b"scorer weak")
        self._write("frugalgpt-scorers/candidate-1/model.bin", b"scorer strong")
        self._write("frugalgpt-policy.json", {
            "model_ids": list(EXPECTED_MODEL_PAIR.values()), "budget": 0.02,
            "thresholds": [0.5], "quantiles": [0.5],
            "objective_quality": 0.9, "expected_cost": 0.01,
        })
        self._write("frugalgpt-strategy.json", {
            "budget": {"0.02": {"model_list": list(EXPECTED_MODEL_PAIR.values()),
                                "thres_list": [0.5], "quantile": [0.5]}}
        })
        self.provenance = {
            "schema_version": "routerbench-phase2-artifacts-v1",
            "phase": "training_and_artifact_preparation", "dataset": EXPECTED_DATASET,
            "model_pair": EXPECTED_MODEL_PAIR,
            "upstream": {"frugalgpt_commit": FRUGAL, "llm_routing_engine_commit": EXPECTED_LRE_COMMIT},
            "embedding": {"model_id": EXPECTED_EMBED_MODEL_ID, "revision": EXPECTED_EMBED_REVISION,
                          "snapshot_tree_sha256": "b" * 64, "manifest_sha256": "c" * 64},
            "input": {"dataset_sha256": EXPECTED_DATASET["sha256"],
                      "model_pair": EXPECTED_MODEL_PAIR,
                      "rows": {"train": 10, "validation": 2}, "manifest_sha256": "a" * 64,
                      "partition_sha256": {"train": "d" * 64, "validation": "e" * 64}},
            "rows": {"train": 10, "validation": 2},
            "training_config": {"seed": 42, "lre_router": {}, "lre_verifier": {},
                                "frugalgpt_score": {}, "frugalgpt_budget_candidates": 2,
                                "lre_calibration_grid": 2},
            "calibration": {"frugalgpt": {"model_ids": list(EXPECTED_MODEL_PAIR.values()),
                                          "budget": 0.02, "thresholds": [0.5],
                                          "quantiles": [0.5], "objective_quality": 0.9,
                                          "expected_cost": 0.01}, "lre_router_alpha": 0.5,
                            "lre_cascade_alpha": 0.6, "lre_verifier_tau": 0.4,
                            "quality_retention": 0.95},
            "held_out_test_access": False,
        }
        self._refresh_hashes()

    def tearDown(self):
        self.temp.cleanup()

    def _write(self, relative, value):
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(json.dumps(value), encoding="utf-8")

    def _refresh_hashes(self):
        self.provenance["artifacts_sha256"] = {
            p.relative_to(self.root).as_posix(): digest(p)
            for p in sorted(self.root.rglob("*")) if p.is_file() and p.name != "provenance.json"
        }
        (self.root / "provenance.json").write_text(json.dumps(self.provenance), encoding="utf-8")

    def test_accepts_complete_matching_package(self):
        result = validate_phase2_artifacts(self.root)
        self.assertEqual(result["status"], "valid")
        self.assertTrue(result["artifact_hashes_verified"])
        self.assertFalse(result["held_out_test_access"])

    def test_rejects_changed_file_hash(self):
        (self.root / "lre-router/weights.npz").write_bytes(b"tampered")
        with self.assertRaisesRegex(ArtifactValidationError, "integrity mismatch"):
            validate_phase2_artifacts(self.root)

    def test_rejects_unexpected_file(self):
        (self.root / "unexpected.bin").write_bytes(b"extra")
        with self.assertRaisesRegex(ArtifactValidationError, "integrity mismatch"):
            validate_phase2_artifacts(self.root)

    def test_rejects_test_partition_metadata(self):
        self.provenance["rows"]["test"] = 1
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "exactly train and validation"):
            validate_phase2_artifacts(self.root)

    def test_rejects_wrong_embedding_revision(self):
        self.provenance["embedding"]["revision"] = "0" * 40
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "embedding model ID/revision"):
            validate_phase2_artifacts(self.root)

    def test_rejects_config_alpha_differing_from_calibration(self):
        config = json.loads((self.root / "lre-verifier/config.json").read_text(encoding="utf-8"))
        config["alpha_cascade_default"] = 0.9
        self._write("lre-verifier/config.json", config)
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "calibrated provenance"):
            validate_phase2_artifacts(self.root)

    def test_rejects_strategy_policy_mismatch(self):
        self._write("frugalgpt-strategy.json", {
            "budget": {"0.02": {"model_list": list(EXPECTED_MODEL_PAIR.values()),
                                "thres_list": [0.9], "quantile": [0.5]}}
        })
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "does not match"):
            validate_phase2_artifacts(self.root)


if __name__ == "__main__":
    unittest.main()
