"""Portable, train-only handoff package for the Phase 2 training run.

The builder copies exactly three files by name: train rows, validation rows and
the train/validation-only manifest. It never lists, globs or opens test
partitions, the full split manifest or the test manifest. Every copied file is
validated by validate_training_inputs before the handoff is written.

The handoff is an input bundle for an external, budget-approved executor. It
does not start training and does not include model weights or the embedding
snapshot. An optional embedding manifest is validated and recorded by hash only.
"""
from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

from benchmark.phase2_inputs import (
    EXPECTED_DATASET,
    EXPECTED_EMBED_MODEL_ID,
    EXPECTED_EMBED_REVISION,
    EXPECTED_LRE_COMMIT,
    EXPECTED_MODEL_PAIR,
    TrainingInputError,
    sha256_file,
    validate_embedding_snapshot,
    validate_training_inputs,
)

HANDOFF_SCHEMA = "routerbench-phase2-train-handoff-v1"
FRUGALGPT_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
HANDOFF_INPUTS = {
    "train": "routerbench-train.jsonl",
    "validation": "routerbench-validation.jsonl",
    "manifest": "routerbench-train-validation-manifest.json",
}
HANDOFF_META = "handoff.json"
# Never copied, never read. Listed only so the handoff can document the exclusion.
EXCLUDED_INPUTS = (
    "routerbench-test.jsonl",
    "routerbench-test-manifest.json",
    "routerbench-split-manifest.json",
    "routerbench-0shot-normalized.jsonl",
)
TRAINING_COMMAND = (
    "python experiments/routerbench_train_only.py"
    " --train-rows <handoff>/routerbench-train.jsonl"
    " --validation-rows <handoff>/routerbench-validation.jsonl"
    " --manifest <handoff>/routerbench-train-validation-manifest.json"
    " --frugalgpt-src <upstream FrugalGPT>/src"
    " --lre-root <upstream llm-routing-engine>"
    " --embed-model-path <local snapshot>/119db08db89d1ebea18d6ca349f22ef21052e0d5"
    " --embed-model-manifest <embedding manifest>"
    " --artifacts-dir <fresh empty directory>"
    " --seed 42 --quality-retention 0.95"
)


class HandoffError(ValueError):
    """Raised when a handoff cannot be built or verified."""


def _file_entry(path: Path) -> dict[str, Any]:
    return {"sha256": sha256_file(path), "bytes": path.stat().st_size}


def build_handoff(
    source_dir: str | Path,
    output_dir: str | Path,
    *,
    embed_manifest: str | Path | None = None,
    embed_snapshot: str | Path | None = None,
) -> dict[str, Any]:
    """Copy and validate only the train/validation inputs into a fresh output directory."""
    source = Path(source_dir).resolve()
    output = Path(output_dir).resolve()
    if output.exists() and any(output.iterdir()):
        raise HandoffError(f"refusing to write into non-empty handoff directory: {output}")
    sources = {key: source / name for key, name in HANDOFF_INPUTS.items()}
    missing = sorted(name for name, path in sources.items() if not path.is_file())
    if missing:
        raise HandoffError(f"required train/validation inputs are missing: {missing}")

    provenance = validate_training_inputs(
        sources["train"], sources["validation"], sources["manifest"]
    )

    embedding: dict[str, Any] | None = None
    if (embed_manifest is None) != (embed_snapshot is None):
        raise HandoffError("embed_manifest and embed_snapshot must be supplied together")
    if embed_manifest is not None and embed_snapshot is not None:
        snapshot = validate_embedding_snapshot(embed_snapshot, embed_manifest)
        embedding = {
            "repo_id": EXPECTED_EMBED_MODEL_ID,
            "revision": EXPECTED_EMBED_REVISION,
            "manifest_sha256": sha256_file(Path(embed_manifest)),
            "tree_sha256": snapshot["tree_sha256"],
        }

    output.mkdir(parents=True, exist_ok=True)
    for key, name in HANDOFF_INPUTS.items():
        shutil.copyfile(sources[key], output / name)

    meta = {
        "schema_version": HANDOFF_SCHEMA,
        "held_out_test_access": False,
        "pins": {
            "dataset": EXPECTED_DATASET,
            "model_pair": EXPECTED_MODEL_PAIR,
            "lre_commit": EXPECTED_LRE_COMMIT,
            "frugalgpt_commit": FRUGALGPT_COMMIT,
            "embedding": {"model_id": EXPECTED_EMBED_MODEL_ID, "revision": EXPECTED_EMBED_REVISION},
        },
        "rows": provenance["rows"],
        "partition_sha256": provenance["partition_sha256"],
        "manifest_sha256": provenance["manifest_sha256"],
        "files": {name: _file_entry(output / name) for name in HANDOFF_INPUTS.values()},
        "embedding_snapshot_required": embedding,
        "excluded_inputs": list(EXCLUDED_INPUTS),
        "training_command": TRAINING_COMMAND,
    }
    (output / HANDOFF_META).write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return meta


def verify_handoff(handoff_dir: str | Path) -> dict[str, Any]:
    """Re-check the file set, every hash and the training-input validation."""
    root = Path(handoff_dir).resolve()
    meta_path = root / HANDOFF_META
    if not meta_path.is_file():
        raise HandoffError("handoff.json is missing")
    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("schema_version") != HANDOFF_SCHEMA or meta.get("held_out_test_access") is not False:
        raise HandoffError("unsupported handoff schema or held-out access declared")
    expected_files = set(HANDOFF_INPUTS.values())
    actual_files = {p.name for p in root.iterdir() if p.is_file()}
    if actual_files != expected_files | {HANDOFF_META}:
        raise HandoffError(
            f"unexpected handoff file set; extra={sorted(actual_files - expected_files - {HANDOFF_META})}, "
            f"missing={sorted((expected_files | {HANDOFF_META}) - actual_files)}"
        )
    if any(p.is_dir() for p in root.iterdir()):
        raise HandoffError("handoff directory must not contain subdirectories")
    if meta.get("files") != {name: _file_entry(root / name) for name in expected_files}:
        raise HandoffError("handoff file hashes or sizes do not match handoff.json")
    try:
        provenance = validate_training_inputs(
            root / HANDOFF_INPUTS["train"], root / HANDOFF_INPUTS["validation"], root / HANDOFF_INPUTS["manifest"]
        )
    except TrainingInputError as exc:
        raise HandoffError(f"handoff inputs failed train/validation validation: {exc}") from exc
    if provenance["rows"] != meta.get("rows") or provenance["partition_sha256"] != meta.get("partition_sha256"):
        raise HandoffError("handoff row counts or partition hashes differ from handoff.json")
    return {"status": "valid", "rows": provenance["rows"], "partition_sha256": provenance["partition_sha256"]}
