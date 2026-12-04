"""Fail-closed validation for Phase 2 train/validation-only inputs.

This module deliberately has no test-partition path or loader. A Phase 2
process can validate only the two partitions passed to it.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


EXPECTED_DATASET = {
    "repo": "withmartian/routerbench",
    "revision": "a4dcf98b60f1faf85c572ee5f20cc0069ca0501a",
    "file": "routerbench_0shot.pkl",
    "sha256": "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d",
    "bytes": 99_567_659,
}
EXPECTED_MODEL_PAIR = {
    "weak": "mistralai/mistral-7b-chat",
    "strong": "gpt-4-1106-preview",
}
EXPECTED_LRE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"
EXPECTED_EMBED_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
EXPECTED_EMBED_REVISION = "119db08db89d1ebea18d6ca349f22ef21052e0d5"


def is_usable_candidate_answer(value: Any) -> bool:
    """Return false for empty or serialized-missing candidate responses."""
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value.strip().casefold() not in {"nan", "none", "null", "n/a", "[missing]", "<missing>"}
    )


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
    if manifest.get("dataset") != EXPECTED_DATASET:
        raise TrainingInputError("training manifest does not identify the pinned RouterBench dataset")
    if manifest.get("model_pair") != EXPECTED_MODEL_PAIR:
        raise TrainingInputError("training manifest model pair differs from the frozen candidate pair")
    if manifest.get("upstream_lre_commit") != EXPECTED_LRE_COMMIT:
        raise TrainingInputError("training manifest LRE source pin differs from the frozen revision")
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
    if (
        split_metadata.get("method") != "eval_name_stratified_prompt_grouped"
        or split_metadata.get("seed") != 42
        or split_metadata.get("validation_seed") != 43
        or split_metadata.get("validation_fraction_of_train") != 0.1
        or split_metadata.get("prompt_cross_split_duplicates") != 0
    ):
        raise TrainingInputError("training manifest does not match the frozen split protocol")
    partition_files = manifest.get("partition_files")
    if not isinstance(partition_files, dict) or set(partition_files) != {"train", "validation"}:
        raise TrainingInputError("training manifest must describe exactly train and validation files")

    observed_paths = {"train": train_path, "validation": validation_path}
    all_ids: set[str] = set()
    prompt_splits: dict[str, str] = {}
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
        expected_entries = expected_rows[split_name]
        if not isinstance(expected_entries, list):
            raise TrainingInputError(f"{split_name} manifest row list is invalid")
        expected_by_id = {}
        for item in expected_entries:
            if not isinstance(item, dict) or set(item) != {"query_id", "source_row", "eval_name"}:
                raise TrainingInputError(f"{split_name} manifest row identity is malformed")
            expected_by_id[str(item["query_id"])] = (item["source_row"], item["eval_name"])
        if len(ids) != len(expected_by_id) or set(ids) != set(expected_by_id):
            raise TrainingInputError(f"{split_name} row IDs do not match the frozen manifest")
        for row in rows:
            candidates = row.get("candidates")
            if not isinstance(candidates, dict) or set(candidates) != {"weak", "strong"}:
                raise TrainingInputError(f"{split_name} row has invalid candidate response fields")
            for tier in ("weak", "strong"):
                candidate = candidates[tier]
                if not isinstance(candidate, dict) or candidate.get("model_id") != EXPECTED_MODEL_PAIR[tier]:
                    raise TrainingInputError(f"{split_name} row has invalid {tier} candidate metadata")
                if not is_usable_candidate_answer(candidate.get("answer")):
                    raise TrainingInputError(
                        f"{split_name} row contains a missing/empty {tier} candidate answer"
                    )
            query_id = str(row["query_id"])
            source_row = row.get("source_row")
            prompt = row.get("prompt")
            if not isinstance(source_row, int) or source_row < 0 or not isinstance(prompt, str) or not prompt.strip():
                raise TrainingInputError(f"{split_name} row has invalid source identity or prompt")
            normalized_prompt = " ".join(prompt.casefold().split())
            prompt_hash = hashlib.sha256(normalized_prompt.encode("utf-8")).hexdigest()
            expected_id = hashlib.sha256(
                f"{EXPECTED_DATASET['sha256']}:{source_row}:{prompt_hash}".encode("utf-8")
            ).hexdigest()
            if query_id != expected_id:
                raise TrainingInputError(f"{split_name} query ID is not derived from the pinned source row")
            if expected_by_id[query_id] != (source_row, row.get("eval_name")):
                raise TrainingInputError(f"{split_name} row identity differs from the frozen manifest")
            prior_split = prompt_splits.setdefault(prompt_hash, split_name)
            if prior_split != split_name:
                raise TrainingInputError("normalized prompt appears in both train and validation")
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



def validate_embedding_snapshot(snapshot_path: str | Path, manifest_path: str | Path) -> dict[str, Any]:
    """Verify the exact pinned, runtime-file-only MiniLM snapshot artifact."""
    snapshot = Path(snapshot_path)
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    if manifest.get("repo_id") != EXPECTED_EMBED_MODEL_ID:
        raise TrainingInputError("embedding manifest model ID differs from the pinned model")
    if manifest.get("revision") != EXPECTED_EMBED_REVISION:
        raise TrainingInputError("embedding manifest revision differs from the pinned revision")
    expected_files = manifest.get("files")
    if not isinstance(expected_files, dict) or not expected_files:
        raise TrainingInputError("embedding manifest must contain a non-empty file hash map")
    actual_files = {}
    manifest_resolved = Path(manifest_path).resolve()
    for path in sorted(snapshot.rglob("*")):
        if not path.is_file():
            continue
        # The provisioner may write its own manifest beside the runtime files. Exclude only that file.
        if path.resolve() == manifest_resolved:
            continue
        relative = path.relative_to(snapshot)
        if any(part.startswith(".") for part in relative.parts):
            continue
        actual_files[relative.as_posix()] = sha256_file(path)
    if actual_files != expected_files:
        raise TrainingInputError("local embedding snapshot files do not match the pinned manifest")
    tree_digest = hashlib.sha256(json.dumps(actual_files, sort_keys=True).encode("utf-8")).hexdigest()
    if manifest.get("tree_sha256") != tree_digest:
        raise TrainingInputError("embedding snapshot tree SHA-256 does not match its manifest")
    required = {"config.json", "modules.json", "tokenizer.json", "1_Pooling/config.json"}
    if not required.issubset(actual_files):
        raise TrainingInputError("embedding snapshot is missing required Sentence-Transformers files")
    if not ({"model.safetensors", "pytorch_model.bin"} & set(actual_files)):
        raise TrainingInputError("embedding snapshot is missing its PyTorch model weights")
    return {
        "repo_id": EXPECTED_EMBED_MODEL_ID,
        "revision": EXPECTED_EMBED_REVISION,
        "files": actual_files,
        "tree_sha256": tree_digest,
    }
