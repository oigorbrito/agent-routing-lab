"""Synthetic-fixture tests for the train-only Phase 2 handoff. No real RouterBench data."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from benchmark.phase2_handoff import HandoffError, build_handoff, verify_handoff
from benchmark.phase2_inputs import EXPECTED_DATASET, EXPECTED_LRE_COMMIT, EXPECTED_MODEL_PAIR, TrainingInputError

HELDOUT_MARKER = "HELDOUT-MARKER-SHOULD-NEVER-APPEAR"


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _row(split: str, source_row: int) -> dict:
    prompt = f"synthetic question {source_row} for split {split}"
    prompt_hash = _sha(" ".join(prompt.casefold().split()))
    return {
        "split": split,
        "query_id": _sha(f"{EXPECTED_DATASET['sha256']}:{source_row}:{prompt_hash}"),
        "source_row": source_row,
        "prompt": prompt,
        "eval_name": "synthetic",
        "candidates": {
            "weak": {"model_id": EXPECTED_MODEL_PAIR["weak"], "answer": "weak answer"},
            "strong": {"model_id": EXPECTED_MODEL_PAIR["strong"], "answer": "strong answer"},
        },
    }


def _jsonl(rows: list[dict]) -> str:
    return "".join(json.dumps(row) + "\n" for row in rows)


class HandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.base = Path(self.temp.name)
        self.source = self.base / "provisioned"
        self.source.mkdir()
        train = [_row("train", i) for i in range(4)]
        validation = [_row("validation", i) for i in range(4, 6)]
        test = [_row("test", i) for i in range(6, 8)]
        test[0]["prompt"] = HELDOUT_MARKER
        (self.source / "routerbench-train.jsonl").write_text(_jsonl(train), encoding="utf-8")
        (self.source / "routerbench-validation.jsonl").write_text(_jsonl(validation), encoding="utf-8")
        (self.source / "routerbench-test.jsonl").write_text(_jsonl(test), encoding="utf-8")
        (self.source / "routerbench-split-manifest.json").write_text(
            json.dumps({"held_out": HELDOUT_MARKER}), encoding="utf-8")
        (self.source / "routerbench-test-manifest.json").write_text(
            json.dumps({"held_out": HELDOUT_MARKER}), encoding="utf-8")
        files = {"train": self.source / "routerbench-train.jsonl",
                 "validation": self.source / "routerbench-validation.jsonl"}
        partition_files = {
            split: {"file": path.name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                    "rows": len(rows)}
            for (split, path), rows in zip(files.items(), (train, validation), strict=True)
        }
        manifest = {
            "schema_version": "routerbench-train-validation-input-v1",
            "dataset": EXPECTED_DATASET,
            "upstream_lre_commit": EXPECTED_LRE_COMMIT,
            "model_pair": EXPECTED_MODEL_PAIR,
            "split": {
                "method": "eval_name_stratified_prompt_grouped", "seed": 42, "validation_seed": 43,
                "validation_fraction_of_train": 0.1, "prompt_cross_split_duplicates": 0,
                "counts": {"train": len(train), "validation": len(validation)},
            },
            "partition_scope": "train_validation_only",
            "partition_files": partition_files,
            "rows": {
                "train": [{"query_id": r["query_id"], "source_row": r["source_row"], "eval_name": r["eval_name"]} for r in train],
                "validation": [{"query_id": r["query_id"], "source_row": r["source_row"], "eval_name": r["eval_name"]} for r in validation],
            },
        }
        (self.source / "routerbench-train-validation-manifest.json").write_text(
            json.dumps(manifest), encoding="utf-8")
        self.output = self.base / "handoff"

    def tearDown(self):
        self.temp.cleanup()

    def test_build_copies_only_train_validation_and_manifest(self):
        meta = build_handoff(self.source, self.output)
        names = sorted(p.name for p in self.output.iterdir())
        self.assertEqual(names, sorted([
            "handoff.json", "routerbench-train-validation-manifest.json",
            "routerbench-train.jsonl", "routerbench-validation.jsonl",
        ]))
        for path in self.output.iterdir():
            self.assertNotIn(HELDOUT_MARKER, path.read_text(encoding="utf-8"))
        self.assertFalse(meta["held_out_test_access"])
        self.assertEqual(meta["rows"], {"train": 4, "validation": 2})

    def test_build_succeeds_without_any_test_partition(self):
        (self.source / "routerbench-test.jsonl").unlink()
        (self.source / "routerbench-test-manifest.json").unlink()
        build_handoff(self.source, self.output)
        verify_handoff(self.output)

    def test_verify_accepts_fresh_build(self):
        build_handoff(self.source, self.output)
        result = verify_handoff(self.output)
        self.assertEqual(result["status"], "valid")
        self.assertEqual(result["rows"], {"train": 4, "validation": 2})

    def test_build_refuses_non_empty_output(self):
        self.output.mkdir()
        (self.output / "stale.txt").write_text("x", encoding="utf-8")
        with self.assertRaisesRegex(HandoffError, "non-empty"):
            build_handoff(self.source, self.output)

    def test_build_rejects_tampered_source_partition(self):
        path = self.source / "routerbench-train.jsonl"
        path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        with self.assertRaises(TrainingInputError):
            build_handoff(self.source, self.output)

    def test_build_rejects_missing_required_input(self):
        (self.source / "routerbench-validation.jsonl").unlink()
        with self.assertRaisesRegex(HandoffError, "missing"):
            build_handoff(self.source, self.output)

    def test_verify_detects_modified_copy(self):
        build_handoff(self.source, self.output)
        path = self.output / "routerbench-validation.jsonl"
        path.write_text(path.read_text(encoding="utf-8").replace("synthetic", "edited", 1), encoding="utf-8")
        with self.assertRaisesRegex(HandoffError, "hashes or sizes"):
            verify_handoff(self.output)

    def test_verify_detects_extra_file(self):
        build_handoff(self.source, self.output)
        (self.output / "routerbench-test.jsonl").write_text("late", encoding="utf-8")
        with self.assertRaisesRegex(HandoffError, "unexpected handoff file set"):
            verify_handoff(self.output)

    def test_embedding_requires_manifest_and_snapshot_together(self):
        with self.assertRaisesRegex(HandoffError, "supplied together"):
            build_handoff(self.source, self.output, embed_manifest=self.base / "m.json")


if __name__ == "__main__":
    unittest.main()
