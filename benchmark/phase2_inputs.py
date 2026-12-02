"""Fail-closed validation for Phase 2 train/validation-only inputs.

This module deliberately has no test-partition path or loader. A Phase 2
process can validate only the two partitions passed to it.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


class TrainingInputError(ValueError):
    """Raised when train/validation inputs violate the frozen partition contract."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise TrainingInputError(f"invalid JSONL at {path}:{line_number}: {exc}") from exc
            if not isinstance(row, dict):
                raise TrainingInputError(f"expected JSON object at {path}:{line_number}")
            rows.append(row)
    return rows


def validate_training_inputs(
    train_rows_path: str | Path,
    validation_rows_path: str | Path,
    manifest_path: str | Path,
) -> dict[str, Any]:
    """Validate exact train and validation rows without opening any test input."""
    train_path = Path(train_rows_path)
    validation_path = Path(validation_rows_path)
    manifest_file = Path(manifest_path)
    manifest = json.loads(manifest_file.read_text(encoding="utf-8"))

    allowed_manifest_keys = {
        "schema_version", "dataset", "upstream_lre_commit", "model_pair",
        "split", "partition_scope", "partition_files", "rows",
    }
    if set(manifest) != allowed_manifest_keys:
        raise TrainingInputError("training manifest contains unknown fields or held-out partition metadata")
    if manifest.get("schema_version") != "routerbench-train-validation-input-v1":
        raise TrainingInputError("unsupported train/validation manifest schema")
    if manifest.get("partition_scope") != "train_validation_only":
        raise TrainingInputError("manifest is not explicitly scoped to train and validation")
    expected_rows = manifest.get("rows")
    if not isinstance(expected_rows, dict) or set(expected_rows) != {"train", "validation"}:
        raise TrainingInputError("training manifest must contain exactly train and validation row IDs")
    if "test" in expected_rows or "test" in manifest.get("partition_files", {}):
        raise TrainingInputError("training manifest must not expose a test partition")
    split_metadata = manifest.get("split")
    expected_split_keys = {
        "method", "seed", "validation_seed", "validation_fraction_of_train",
        "prompt_cross_split_duplicates", "counts",
    }
    if not isinstance(split_metadata, dict) or set(split_metadata) != expected_split_keys:
        raise TrainingInputError("training manifest split metadata contains unexpected fields")
    partition_files = manifest.get("partition_files")
    if not isinstance(partition_files, dict) or set(partition_files) != {"train", "validation"}:
        raise TrainingInputError("training manifest must describe exactly train and validation files")

    observed_paths = {"train": train_path, "validation": validation_path}
    all_ids: set[str] = set()
    counts: dict[str, int] = {}
    hashes: dict[str, str] = {}
    for split_name, path in observed_paths.items():
        metadata = partition_files[split_name]
        if set(metadata) != {"file", "sha256", "rows"}:
            raise TrainingInputError(f"{split_name} manifest entry contains unexpected metadata")
        if path.name != metadata.get("file"):
            raise TrainingInputError(f"{split_name} input filename does not match its manifest")
        actual_hash = sha256_file(path)
        if actual_hash != metadata.get("sha256"):
            raise TrainingInputError(f"{split_name} input SHA-256 does not match its manifest")
        rows = read_jsonl(path)
        if len(rows) != metadata.get("rows"):
            raise TrainingInputError(f"{split_name} row count does not match its manifest")
        ids = [str(row.get("query_id", "")) for row in rows]
        if not rows or any(not value for value in ids) or len(ids) != len(set(ids)):
            raise TrainingInputError(f"{split_name} input is empty or contains missing/duplicate query IDs")
        if any(row.get("split") != split_name for row in rows):
            raise TrainingInputError(f"{split_name} file contains a row from another split")
        expected_ids = [str(item.get("query_id", "")) for item in expected_rows[split_name]]
        if len(ids) != len(expected_ids) or set(ids) != set(expected_ids):
            raise TrainingInputError(f"{split_name} row IDs do not match the frozen manifest")
        overlap = all_ids.intersection(ids)
        if overlap:
            raise TrainingInputError(f"train/validation overlap detected ({len(overlap)} IDs)")
        all_ids.update(ids)
        counts[split_name] = len(rows)
        hashes[split_name] = actual_hash

    if manifest.get("split", {}).get("counts") != counts:
        raise TrainingInputError("train/validation counts do not match manifest metadata")
    return {
        "status": "valid",
        "dataset_sha256": manifest.get("dataset", {}).get("sha256"),
        "model_pair": manifest.get("model_pair"),
        "rows": counts,
        "partition_sha256": hashes,
        "manifest_sha256": sha256_file(manifest_file),
    }
