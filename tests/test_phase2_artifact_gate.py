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
            "objective_quality": 0.93, "expected_cost": 0.01,
            "quality_reference": 0.95, "quality_floor": 0.9025,
            "quality_retention_target": 0.95,
        })
        self._write("frugalgpt-strategy.json", {
            "budget": {"0.02": {"model_list": list(EXPECTED_MODEL_PAIR.values()),
                                "thres_list": [0.5], "quantile": [0.5]}}
        })
        self.provenance = {
            "schema_version": "routerbench-phase2-artifacts-v2",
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
            "training_config": {
                "seed": 42, "lre_router": {}, "lre_verifier": {},
                "frugalgpt_score": {
                    "architecture": "distilbert-base-uncased", "epochs": 1,
                    "per_device_train_batch_size": 32, "per_device_eval_batch_size": 64,
                    "max_length": 128, "warmup_ratio": 0.1, "warmup_steps": 1,
                    "weight_decay": 0.01,
                    "native_internal_validation_fraction": 0.2, "seed": 2024,
                    "selection_metric": "eval_accuracy",
                    "training_metrics_by_candidate": {
                        model_id: {
                            "training": {"train_runtime": 10.0, "train_steps_per_second": 1.0, "train_loss": 0.4},
                            "internal_validation": {"eval_accuracy": 0.8},
                        } for model_id in EXPECTED_MODEL_PAIR.values()
                    },
                    "validation_metrics_by_candidate": {
                        model_id: {"roc_auc": 0.7, "brier_score": 0.1,
                                   "brier_skill_vs_prevalence": 0.6, "positive_rate": 0.5}
                        for model_id in EXPECTED_MODEL_PAIR.values()
                    },
                },
                "frugalgpt_budget_candidates": 2, "lre_calibration_grid": 2,
            },
            "calibration": {
                "frugalgpt": {
                    "model_ids": list(EXPECTED_MODEL_PAIR.values()), "budget": 0.02,
                    "thresholds": [0.5], "quantiles": [0.5],
                    "objective_quality": 0.93, "expected_cost": 0.01,
                    "quality_reference": 0.95, "quality_floor": 0.9025,
                    "quality_retention_target": 0.95,
                },
                "lre_router_alpha": 0.5, "lre_reference_quality": 0.95,
                "lre_router_validation_quality": 0.93,
                "lre_router_quality_floor": 0.9025,
                "lre_cascade_alpha": 0.6, "lre_verifier_tau": 0.4,
                "lre_cascade_validation_quality": 0.94,
                "lre_cascade_quality_floor": 0.9025,
                "quality_retention": 0.95,
            },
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


    def test_rejects_frugalgpt_scorer_that_does_not_beat_validation_baselines(self):
        self.provenance["training_config"]["frugalgpt_score"]["validation_metrics_by_candidate"][
            EXPECTED_MODEL_PAIR["weak"]
        ]["brier_skill_vs_prevalence"] = -0.01
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "did not beat validation baselines"):
            validate_phase2_artifacts(self.root)

    def test_rejects_policy_below_quality_retention_floor(self):
        policy = json.loads((self.root / "frugalgpt-policy.json").read_text(encoding="utf-8"))
        policy["objective_quality"] = 0.8
        self._write("frugalgpt-policy.json", policy)
        self.provenance["calibration"]["frugalgpt"] = policy
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "quality-retention floor"):
            validate_phase2_artifacts(self.root)

    def test_rejects_lre_calibration_below_quality_floor(self):
        self.provenance["calibration"]["lre_cascade_validation_quality"] = 0.8
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "quality-retention floor"):
            validate_phase2_artifacts(self.root)

    def test_rejects_out_of_range_lre_quality_provenance(self):
        self.provenance["calibration"]["lre_reference_quality"] = 1.1
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "must be in"):
            validate_phase2_artifacts(self.root)

    def test_rejects_out_of_range_frugalgpt_policy_quality(self):
        policy = json.loads((self.root / "frugalgpt-policy.json").read_text(encoding="utf-8"))
        policy["quality_reference"] = 1.1
        policy["quality_floor"] = 1.045
        self._write("frugalgpt-policy.json", policy)
        self.provenance["calibration"]["frugalgpt"] = policy
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "out of range"):
            validate_phase2_artifacts(self.root)

    def _set_strategy(self, budget_key, model_list=None, thresholds=None, quantiles=None):
        self._write("frugalgpt-strategy.json", {
            "budget": {
                budget_key: {
                    "model_list": list(EXPECTED_MODEL_PAIR.values()) if model_list is None else model_list,
                    "thres_list": [0.5] if thresholds is None else thresholds,
                    "quantile": [0.5] if quantiles is None else quantiles,
                }
            }
        })
        self._refresh_hashes()

    def test_rejects_strategy_policy_mismatch(self):
        self._set_strategy("0.02", thresholds=[0.9])
        with self.assertRaisesRegex(ArtifactValidationError, "does not match"):
            validate_phase2_artifacts(self.root)

    def test_rejects_strategy_with_reversed_model_order(self):
        self._set_strategy("0.02", model_list=list(reversed(EXPECTED_MODEL_PAIR.values())))
        with self.assertRaisesRegex(ArtifactValidationError, "model order"):
            validate_phase2_artifacts(self.root)

    def test_rejects_reversed_policy_and_strategy_model_order(self):
        reversed_models = list(reversed(EXPECTED_MODEL_PAIR.values()))
        policy = json.loads((self.root / "frugalgpt-policy.json").read_text(encoding="utf-8"))
        policy["model_ids"] = reversed_models
        self._write("frugalgpt-policy.json", policy)
        self.provenance["calibration"]["frugalgpt"] = policy
        strategy = json.loads((self.root / "frugalgpt-strategy.json").read_text(encoding="utf-8"))
        strategy["budget"]["0.02"]["model_list"] = reversed_models
        self._write("frugalgpt-strategy.json", strategy)
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "model IDs or order"):
            validate_phase2_artifacts(self.root)

    def test_rejects_strategy_under_different_budget_key(self):
        self._set_strategy("0.020")
        with self.assertRaisesRegex(ArtifactValidationError, "exact calibrated budget key"):
            validate_phase2_artifacts(self.root)

    def test_rejects_threshold_outside_distance_range(self):
        policy = json.loads((self.root / "frugalgpt-policy.json").read_text(encoding="utf-8"))
        policy["thresholds"] = [1.01]
        self._write("frugalgpt-policy.json", policy)
        self.provenance["calibration"]["frugalgpt"] = policy
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "thresholds"):
            validate_phase2_artifacts(self.root)

    def test_rejects_quantile_outside_optimizer_bounds(self):
        policy = json.loads((self.root / "frugalgpt-policy.json").read_text(encoding="utf-8"))
        policy["quantiles"] = [0.0]
        self._write("frugalgpt-policy.json", policy)
        self.provenance["calibration"]["frugalgpt"] = policy
        self._refresh_hashes()
        with self.assertRaisesRegex(ArtifactValidationError, "quantiles"):
            validate_phase2_artifacts(self.root)


if __name__ == "__main__":
    unittest.main()
