"""Synthetic-fixture tests for loading a validated Phase 2 package into harness bindings."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmark.phase2_artifacts import ArtifactValidationError
from benchmark.phase2_inputs import (
    EXPECTED_DATASET, EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION,
    EXPECTED_LRE_COMMIT, EXPECTED_MODEL_PAIR,
)
from harness.artifacts import (
    configure_frugalgpt_score_context_limit, lre_bindings, load_phase2_package,
)
from harness.runtime import HarnessRuntime, ModelBinding
from cascade.contracts import ModelResponse
from scripts.provision_phase2_frugalgpt import provision_native_layout
from scripts.provision_phase2_embedding import provision_embedding

FRUGAL = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_valid_package(root: Path) -> None:
    """Write a synthetic package that passes validate_phase2_artifacts."""
    def write(relative, value):
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(value, bytes):
            path.write_bytes(value)
        else:
            path.write_text(json.dumps(value), encoding="utf-8")

    common = {
        "weak_model": EXPECTED_MODEL_PAIR["weak"], "strong_model": EXPECTED_MODEL_PAIR["strong"],
        "embed_model_id": EXPECTED_EMBED_MODEL_ID, "embed_model_revision": EXPECTED_EMBED_REVISION,
        "train_validation_manifest_sha256": "a" * 64, "train_partition_sha256": "d" * 64,
        "validation_partition_sha256": "e" * 64, "seed": 42, "quality_retention_target": 0.95,
        "split": {"train": 10, "val": 2},
    }
    write("lre-router/config.json", {**common, "kind": "mf-router", "alpha_default": 0.5})
    write("lre-router/weights.npz", b"router weights")
    write("lre-verifier/config.json", {**common, "kind": "cascade-verifier", "tau_default": 0.4,
                                       "alpha_cascade_default": 0.6})
    write("lre-verifier/weights.npz", b"verifier weights")
    write("frugalgpt-scorers/candidate-0/model.bin", b"scorer weak")
    write("frugalgpt-scorers/candidate-1/model.bin", b"scorer strong")
    # Transformers derives num_labels from id2label and may omit a literal
    # num_labels key when serializing PretrainedConfig.
    write("frugalgpt-scorers/candidate-0/model/config.json",
          {"model_type": "distilbert",
           "id2label": {"0": "LABEL_0", "1": "LABEL_1"},
           "label2id": {"LABEL_0": 0, "LABEL_1": 1}})
    write("frugalgpt-scorers/candidate-0/model/model.safetensors", b"weak weights")
    write("frugalgpt-scorers/candidate-1/model/config.json",
          {"model_type": "distilbert", "num_labels": 2})
    write("frugalgpt-scorers/candidate-1/model/model.safetensors", b"strong weights")
    policy = {
        "model_ids": list(EXPECTED_MODEL_PAIR.values()), "budget": 0.02,
        "thresholds": [0.5], "quantiles": [0.5],
        "objective_quality": 0.93, "expected_cost": 0.01,
        "quality_reference": 0.95, "quality_floor": 0.9025,
        "quality_retention_target": 0.95,
    }
    write("frugalgpt-policy.json", policy)
    write("frugalgpt-strategy.json", {"budget": {"0.02": {
        "model_list": list(EXPECTED_MODEL_PAIR.values()), "thres_list": [0.5], "quantile": [0.5]}}})
    provenance = {
        "schema_version": "routerbench-phase2-artifacts-v2",
        "phase": "training_and_artifact_preparation", "dataset": EXPECTED_DATASET,
        "model_pair": EXPECTED_MODEL_PAIR,
        "upstream": {"frugalgpt_commit": FRUGAL, "llm_routing_engine_commit": EXPECTED_LRE_COMMIT},
        "embedding": {"model_id": EXPECTED_EMBED_MODEL_ID, "revision": EXPECTED_EMBED_REVISION,
                      "snapshot_tree_sha256": "78fce8bd3822c46425709ed470d5a20c86543d0adddb8117bec74dcbfbafd685", "manifest_sha256": "ad1dbe96c5e065eec2edfad4a612a960ed96b613883b9ee3236d548ac301028b"},
        "input": {"dataset_sha256": EXPECTED_DATASET["sha256"], "model_pair": EXPECTED_MODEL_PAIR,
                  "rows": {"train": 10, "validation": 2}, "manifest_sha256": "a" * 64,
                  "partition_sha256": {"train": "d" * 64, "validation": "e" * 64}},
        "rows": {"train": 10, "validation": 2},
        "training_config": {
            "seed": 42, "lre_router": {}, "lre_verifier": {},
            "frugalgpt_score": {
                "architecture": "distilbert-base-uncased", "epochs": 1,
                "per_device_train_batch_size": 32, "per_device_eval_batch_size": 64,
                "max_length": 128, "warmup_ratio": 0.1, "warmup_steps": 1,
                "weight_decay": 0.01, "native_internal_validation_fraction": 0.2,
                "seed": 2024, "selection_metric": "eval_accuracy",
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
            "frugalgpt": policy,
            "lre_router_alpha": 0.5, "lre_reference_quality": 0.95,
            "lre_router_validation_quality": 0.93, "lre_router_quality_floor": 0.9025,
            "lre_cascade_alpha": 0.6, "lre_verifier_tau": 0.4,
            "lre_cascade_validation_quality": 0.94, "lre_cascade_quality_floor": 0.9025,
            "quality_retention": 0.95,
        },
        "held_out_test_access": False,
        "artifacts_sha256": {
            p.relative_to(root).as_posix(): _digest(p)
            for p in sorted(root.rglob("*")) if p.is_file()
        },
    }
    (root / "provenance.json").write_text(json.dumps(provenance), encoding="utf-8")


class LoaderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name) / "artifacts"
        write_valid_package(self.root)

    def tearDown(self):
        self.temp.cleanup()

    def test_loads_validated_package_with_calibrated_values(self):
        package = load_phase2_package(self.root)
        self.assertEqual(package.lre_cascade_alpha, 0.6)
        self.assertEqual(package.lre_verifier_tau, 0.4)
        self.assertEqual(package.lre_router_alpha, 0.5)
        self.assertEqual(package.lre_router_dir, self.root.resolve() / "lre-router")
        self.assertEqual(len(package.frugalgpt_scorer_dirs), 2)
        self.assertEqual(package.rows, {"train": 10, "validation": 2})
        self.assertEqual(package.frugalgpt_score_max_length, 128)

    def test_configures_native_score_tokenizer_to_validated_context_limit(self):
        package = load_phase2_package(self.root)

        class FakeTokenizer:
            model_max_length = 512

        class FakeScore:
            tokenizer = FakeTokenizer()

        score = FakeScore()
        configured = configure_frugalgpt_score_context_limit(score, package)
        self.assertIs(configured, score)
        self.assertEqual(score.tokenizer.model_max_length, 128)


    def test_provisions_real_native_frugalgpt_directory_contract(self):
        tokenizer = self.root.parent / "tokenizer-source"
        tokenizer.mkdir()
        for name in ("tokenizer.json", "tokenizer_config.json", "vocab.txt"):
            (tokenizer / name).write_text("fixture", encoding="utf-8")
        output = self.root.parent / "native-runtime"
        manifest = provision_native_layout(self.root, output, tokenizer)
        native = output / "native-cascade"
        weak_id, strong_id = EXPECTED_MODEL_PAIR["weak"], EXPECTED_MODEL_PAIR["strong"]
        self.assertTrue((native / weak_id / "config.json").is_file())
        self.assertTrue((native / strong_id / "model.safetensors").is_file())
        self.assertTrue((native / "cascade_strategy.json").is_file())
        self.assertTrue((output / "tokenizer" / "tokenizer.json").is_file())
        self.assertEqual(manifest["model_ids"], [weak_id, strong_id])
        persisted_manifest = json.loads((output / "runtime-manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(persisted_manifest, manifest)
        self.assertEqual(manifest["tokenizer"]["revision"],
                         "12040accade4e8a0f71eabdb258fecc2e7e948be")
        self.assertFalse(manifest["held_out_test_access"])
        self.assertFalse(manifest["provider_calls"])
        leaf_dirs = [p for p in native.rglob("*") if p.is_dir()
                     and not any(child.is_dir() for child in p.iterdir())]
        self.assertEqual({p.relative_to(native).as_posix() for p in leaf_dirs},
                         {weak_id, strong_id})

    def test_embedding_provisioner_filters_to_manifested_runtime_files(self):
        manifest_path = Path(__file__).resolve().parents[1] / "benchmark" / "phase2_embedding_manifest.json"
        source_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        self.assertEqual(_digest(manifest_path),
                         "ad1dbe96c5e065eec2edfad4a612a960ed96b613883b9ee3236d548ac301028b")
        snapshot = self.root.parent / "embedding-snapshot"
        snapshot.mkdir()
        for relative in source_manifest["files"]:
            path = snapshot / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"fixture bytes; hash function is patched for this contract test")
        (snapshot / "unneeded-training-metadata.json").write_text("ignore me", encoding="utf-8")

        def expected_hash(path):
            path = Path(path).resolve()
            if path == manifest_path:
                return "ad1dbe96c5e065eec2edfad4a612a960ed96b613883b9ee3236d548ac301028b"
            relative = path.relative_to(snapshot.resolve()).as_posix()
            return source_manifest["files"][relative]

        output = self.root.parent / "embedding-runtime"
        with patch("scripts.provision_phase2_embedding.file_hash", side_effect=expected_hash):
            result = provision_embedding(self.root, output, snapshot)

        self.assertEqual(result["tree_sha256"], source_manifest["tree_sha256"])
        self.assertEqual(result["manifest_sha256"],
                         "ad1dbe96c5e065eec2edfad4a612a960ed96b613883b9ee3236d548ac301028b")
        self.assertEqual(set(result["files"]), set(source_manifest["files"]))
        self.assertTrue((output / "model.safetensors").is_file())
        self.assertFalse((output / "unneeded-training-metadata.json").exists())
        persisted = json.loads((output / "routerbench-embedding-manifest.json").read_text())
        self.assertEqual(persisted, result)

    def test_refuses_non_empty_native_output(self):
        tokenizer = self.root.parent / "tokenizer-source"
        tokenizer.mkdir()
        for name in ("tokenizer.json", "tokenizer_config.json", "vocab.txt"):
            (tokenizer / name).write_text("fixture", encoding="utf-8")
        output = self.root.parent / "native-runtime"
        output.mkdir()
        (output / "keep.txt").write_text("do not overwrite", encoding="utf-8")
        with self.assertRaises(FileExistsError):
            provision_native_layout(self.root, output, tokenizer)

    def test_rejects_tampered_weights_before_any_binding(self):
        (self.root / "lre-verifier" / "weights.npz").write_bytes(b"tampered")
        with self.assertRaisesRegex(ArtifactValidationError, "integrity mismatch"):
            load_phase2_package(self.root)

    def test_rejects_missing_package(self):
        with self.assertRaises(ArtifactValidationError):
            load_phase2_package(self.root / "does-not-exist")

    def test_bindings_use_cascade_alpha_and_verifier_tau(self):
        package = load_phase2_package(self.root)
        bindings = lre_bindings(package, query_embedding=[0.1, 0.2],
                                answer_embedder=lambda text: [0.0, 0.0])
        self.assertEqual(bindings.alpha, 0.6)
        self.assertEqual(bindings.tau, 0.4)
        self.assertEqual(bindings.router_artifact_dir, str(package.lre_router_dir))
        self.assertEqual(bindings.verifier_artifact_dir, str(package.lre_verifier_dir))
        self.assertEqual((bindings.weak_model_id, bindings.strong_model_id),
                         (EXPECTED_MODEL_PAIR["weak"], EXPECTED_MODEL_PAIR["strong"]))

    def test_bindings_are_accepted_by_harness_runtime_without_loading_weights(self):
        package = load_phase2_package(self.root)
        bindings = lre_bindings(package, query_embedding=[0.1, 0.2],
                                answer_embedder=lambda text: [0.0, 0.0])

        def generate(task):
            return ModelResponse(model_id="x", output="ok", cost=0.0)

        models = {
            EXPECTED_MODEL_PAIR["weak"]: ModelBinding(EXPECTED_MODEL_PAIR["weak"], generate),
            EXPECTED_MODEL_PAIR["strong"]: ModelBinding(EXPECTED_MODEL_PAIR["strong"], generate),
        }
        with HarnessRuntime(models=models, lre=bindings, execution_path="lre") as runtime:
            self.assertEqual(runtime.execution_path, "lre")


if __name__ == "__main__":
    unittest.main()
