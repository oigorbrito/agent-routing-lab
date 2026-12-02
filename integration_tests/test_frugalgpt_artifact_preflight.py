from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from scripts.frugalgpt_native_cascade_smoke import (
    validate_active_scorer_heads,
    validate_artifact_layout,
)


class FrugalGPTArtifactPreflightTests(unittest.TestCase):
    def _fixture(self, root: Path):
        (root / "cascade_strategy.json").write_text("{}", encoding="utf-8")
        for service in ("cheap/model", "strong/model"):
            scorer = root / service
            scorer.mkdir(parents=True)
            (scorer / "config.json").write_text(json.dumps({"model_type": "distilbert", "num_labels": 2}), encoding="utf-8")
            (scorer / "model.safetensors").write_bytes(b"fixture")
        strategy = {
            "budget": {
                "0.01": {
                    "model_list": ["cheap/model", "strong/model"],
                    "thres_list": [0.2, 1.0],
                }
            }
        }
        return strategy

    def test_accepts_exact_native_leaf_scorer_layout(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            self.assertEqual(
                validate_artifact_layout(root, strategy, 0.01),
                ["cheap/model", "strong/model"],
            )

    def test_accepts_additional_native_leaf_scorer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            extra = root / "unexpected"
            extra.mkdir()
            (extra / "config.json").write_text(
                json.dumps({"model_type": "distilbert", "num_labels": 1}), encoding="utf-8"
            )
            (extra / "pytorch_model.bin").write_bytes(b"fixture")
            self.assertEqual(
                validate_artifact_layout(root, strategy, 0.01),
                ["cheap/model", "strong/model"],
            )

    def test_rejects_scorer_without_loadable_weights(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            (root / "cheap/model/model.safetensors").unlink()
            with self.assertRaisesRegex(SystemExit, "scorer weights missing"):
                validate_artifact_layout(root, strategy, 0.01)

    def test_rejects_threshold_count_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            strategy["budget"]["0.01"]["thres_list"] = [0.2]
            with self.assertRaisesRegex(SystemExit, "one finite numeric threshold per model"):
                validate_artifact_layout(root, strategy, 0.01)

    def test_rejects_non_distilbert_scorer(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            config = root / "cheap/model/config.json"
            config.write_text(json.dumps({"model_type": "bert", "num_labels": 2}), encoding="utf-8")
            with self.assertRaisesRegex(SystemExit, "defaults to a DistilBERT tokenizer"):
                validate_artifact_layout(root, strategy, 0.01)

    def test_rejects_non_binary_loaded_active_scorer(self):
        score = SimpleNamespace(
            get_model=lambda: SimpleNamespace(config=SimpleNamespace(num_labels=3))
        )
        with self.assertRaisesRegex(SystemExit, "num_labels=2"):
            validate_active_scorer_heads(["cheap/model"], {"cheap/model": score})

    def test_rejects_path_traversal_service_id(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            strategy["budget"]["0.01"]["model_list"][0] = "../outside"
            with self.assertRaisesRegex(SystemExit, "unsafe scorer service ID"):
                validate_artifact_layout(root, strategy, 0.01)

    def test_rejects_non_finite_threshold(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            strategy["budget"]["0.01"]["thres_list"][0] = float("nan")
            with self.assertRaisesRegex(SystemExit, "finite numeric threshold"):
                validate_artifact_layout(root, strategy, 0.01)


if __name__ == "__main__":
    unittest.main()
