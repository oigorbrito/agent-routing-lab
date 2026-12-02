from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from scripts.frugalgpt_native_cascade_smoke import validate_artifact_layout


class FrugalGPTArtifactPreflightTests(unittest.TestCase):
    def _fixture(self, root: Path):
        (root / "cascade_strategy.json").write_text("{}", encoding="utf-8")
        for service in ("cheap/model", "strong/model"):
            scorer = root / service
            scorer.mkdir(parents=True)
            (scorer / "config.json").write_text("{}", encoding="utf-8")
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

    def test_rejects_strategy_scorer_directory_drift(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            strategy = self._fixture(root)
            (root / "unexpected").mkdir()
            (root / "unexpected" / "config.json").write_text("{}", encoding="utf-8")
            (root / "unexpected" / "pytorch_model.bin").write_bytes(b"fixture")
            with self.assertRaisesRegex(SystemExit, "directory IDs differ"):
                validate_artifact_layout(root, strategy, 0.01)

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
            with self.assertRaisesRegex(SystemExit, "one threshold per model"):
                validate_artifact_layout(root, strategy, 0.01)


if __name__ == "__main__":
    unittest.main()
