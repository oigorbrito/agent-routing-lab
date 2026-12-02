"""Fail-closed validation for externally produced RouterBench Phase 2 artifacts.

This validator checks provenance and file integrity only. It does not load model
weights, run inference, calibrate policies, access held-out data, or benchmark.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path, PurePosixPath
from typing import Any

from benchmark.phase2_inputs import (
    EXPECTED_DATASET,
    EXPECTED_EMBED_MODEL_ID,
    EXPECTED_EMBED_REVISION,
    EXPECTED_LRE_COMMIT,
    EXPECTED_MODEL_PAIR,
)

FRUGALGPT_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
SCHEMA = "routerbench-phase2-artifacts-v1"


class ArtifactValidationError(ValueError):
    """Raised when an artifact package is incomplete or incompatible."""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise ArtifactValidationError(f"{label} is missing or invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ArtifactValidationError(f"{label} must contain a JSON object")
    return value


def _require_finite_number(value: Any, label: str) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ArtifactValidationError(f"{label} must be a finite number")


def _artifact_file_map(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for path in sorted(root.rglob("*")):
        if path.is_symlink():
            raise ArtifactValidationError(f"symbolic links are not accepted in artifact packages: {path}")
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if path.name == "provenance.json":
            continue
        result[relative.as_posix()] = sha256_file(path)
    return result


def validate_phase2_artifacts(artifact_dir: str | Path) -> dict[str, Any]:
    """Validate package structure, provenance, upstream pins, and every file hash."""
    root = Path(artifact_dir).resolve()
    if not root.is_dir():
        raise ArtifactValidationError(f"artifact directory does not exist: {root}")
    provenance_path = root / "provenance.json"
    provenance = _json(provenance_path, "provenance.json")

    if provenance.get("schema_version") != SCHEMA:
        raise ArtifactValidationError("unsupported Phase 2 artifact schema")
    if provenance.get("phase") != "training_and_artifact_preparation":
        raise ArtifactValidationError("unexpected artifact phase")
    if provenance.get("held_out_test_access") is not False:
        raise ArtifactValidationError("provenance must explicitly declare held_out_test_access=false")
    if provenance.get("dataset") != EXPECTED_DATASET:
        raise ArtifactValidationError("dataset identity differs from the frozen RouterBench dataset")
    if provenance.get("model_pair") != EXPECTED_MODEL_PAIR:
        raise ArtifactValidationError("model pair differs from the frozen candidate pair")

    upstream = provenance.get("upstream")
    if not isinstance(upstream, dict) or upstream != {
        "frugalgpt_commit": FRUGALGPT_COMMIT,
        "llm_routing_engine_commit": EXPECTED_LRE_COMMIT,
    }:
        raise ArtifactValidationError("upstream source commits do not match the frozen pins")

    embedding = provenance.get("embedding")
    if not isinstance(embedding, dict):
        raise ArtifactValidationError("embedding provenance is missing")
    if (embedding.get("model_id"), embedding.get("revision")) != (
        EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION
    ):
        raise ArtifactValidationError("embedding model ID/revision differs from the frozen snapshot")
    for key in ("snapshot_tree_sha256", "manifest_sha256"):
        value = embedding.get(key)
        if not isinstance(value, str) or len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
            raise ArtifactValidationError(f"embedding {key} is not a SHA-256 digest")

    input_data = provenance.get("input")
    if not isinstance(input_data, dict):
        raise ArtifactValidationError("input provenance is missing")
    rows = provenance.get("rows")
    if not isinstance(rows, dict) or set(rows) != {"train", "validation"}:
        raise ArtifactValidationError("rows must contain exactly train and validation")
    for split in ("train", "validation"):
        if isinstance(rows[split], bool) or not isinstance(rows[split], int) or rows[split] <= 0:
            raise ArtifactValidationError(f"rows.{split} must be a positive integer")
    if input_data.get("rows") != rows:
        raise ArtifactValidationError("input and top-level row counts differ")
    if input_data.get("dataset_sha256") != EXPECTED_DATASET["sha256"]:
        raise ArtifactValidationError("input dataset digest differs from the frozen dataset")
    if input_data.get("model_pair") != EXPECTED_MODEL_PAIR:
        raise ArtifactValidationError("input model pair differs from the frozen candidate pair")
    for key in ("manifest_sha256",):
        value = input_data.get(key)
        if not isinstance(value, str) or len(value) != 64:
            raise ArtifactValidationError(f"input.{key} is missing or malformed")
    partition_hashes = input_data.get("partition_sha256")
    if not isinstance(partition_hashes, dict) or set(partition_hashes) != {"train", "validation"}:
        raise ArtifactValidationError("input partition hashes must contain only train and validation")
    for split, value in partition_hashes.items():
        if not isinstance(value, str) or len(value) != 64:
            raise ArtifactValidationError(f"input {split} partition hash is malformed")
    if "test" in input_data or "test" in rows:
        raise ArtifactValidationError("held-out partition metadata is forbidden in Phase 2 artifacts")

    training = provenance.get("training_config")
    if not isinstance(training, dict):
        raise ArtifactValidationError("training_config is missing")
    for key in ("seed", "frugalgpt_budget_candidates", "lre_calibration_grid"):
        if isinstance(training.get(key), bool) or not isinstance(training.get(key), int):
            raise ArtifactValidationError(f"training_config.{key} must be an integer")
    for key in ("lre_router", "lre_verifier", "frugalgpt_score"):
        if not isinstance(training.get(key), dict):
            raise ArtifactValidationError(f"training_config.{key} is missing")

    calibration = provenance.get("calibration")
    if not isinstance(calibration, dict) or not isinstance(calibration.get("frugalgpt"), dict):
        raise ArtifactValidationError("calibration metadata is incomplete")
    for key in ("lre_router_alpha", "lre_cascade_alpha", "lre_verifier_tau", "quality_retention"):
        _require_finite_number(calibration.get(key), f"calibration.{key}")
    if not 0 < calibration["quality_retention"] <= 1:
        raise ArtifactValidationError("calibration.quality_retention must be in (0, 1]")

    expected_files = provenance.get("artifacts_sha256")
    if not isinstance(expected_files, dict) or not expected_files:
        raise ArtifactValidationError("artifacts_sha256 must be a non-empty file hash map")
    for name, digest in expected_files.items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts or "\\" in name:
            raise ArtifactValidationError(f"unsafe artifact path in hash manifest: {name!r}")
        if not isinstance(digest, str) or len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ArtifactValidationError(f"invalid SHA-256 for artifact {name!r}")
    actual_files = _artifact_file_map(root)
    if actual_files != expected_files:
        missing = sorted(set(expected_files) - set(actual_files))
        unexpected = sorted(set(actual_files) - set(expected_files))
        changed = sorted(name for name in set(actual_files) & set(expected_files)
                         if actual_files[name] != expected_files[name])
        raise ArtifactValidationError(
            f"artifact file integrity mismatch; missing={missing}, unexpected={unexpected}, changed={changed}"
        )

    required = {
        "lre-router/config.json", "lre-router/weights.npz",
        "lre-verifier/config.json", "lre-verifier/weights.npz",
        "frugalgpt-scorers/candidate-0", "frugalgpt-scorers/candidate-1",
        "frugalgpt-policy.json", "frugalgpt-strategy.json",
    }
    for item in required:
        path = root / item
        if item.endswith(".json") or item.endswith(".npz"):
            if not path.is_file() or path.stat().st_size == 0:
                raise ArtifactValidationError(f"required artifact is missing or empty: {item}")
        elif not path.is_dir() or not any(p.is_file() and p.stat().st_size > 0 for p in path.rglob("*")):
            raise ArtifactValidationError(f"required scorer directory is missing or empty: {item}")

    for name, kind in (("lre-router/config.json", "mf-router"),
                       ("lre-verifier/config.json", "cascade-verifier")):
        config = _json(root / name, name)
        if config.get("kind") != kind:
            raise ArtifactValidationError(f"{name} has the wrong artifact kind")
        if (config.get("weak_model"), config.get("strong_model")) != (
            EXPECTED_MODEL_PAIR["weak"], EXPECTED_MODEL_PAIR["strong"]
        ):
            raise ArtifactValidationError(f"{name} model pair differs from frozen pair")
        if config.get("embed_model_id") != EXPECTED_EMBED_MODEL_ID or config.get("embed_model_revision") != EXPECTED_EMBED_REVISION:
            raise ArtifactValidationError(f"{name} embedding provenance differs from frozen snapshot")
        if config.get("train_validation_manifest_sha256") != input_data["manifest_sha256"]:
            raise ArtifactValidationError(f"{name} input manifest hash differs from provenance")
        if config.get("train_partition_sha256") != partition_hashes["train"]:
            raise ArtifactValidationError(f"{name} train partition hash differs from provenance")
        if config.get("validation_partition_sha256") != partition_hashes["validation"]:
            raise ArtifactValidationError(f"{name} validation partition hash differs from provenance")
        if config.get("seed") != training["seed"]:
            raise ArtifactValidationError(f"{name} training seed differs from provenance")
        if config.get("quality_retention_target") != calibration["quality_retention"]:
            raise ArtifactValidationError(f"{name} quality-retention target differs from provenance")
        if config.get("split") != {"train": rows["train"], "val": rows["validation"]}:
            raise ArtifactValidationError(f"{name} split counts differ from provenance")
        for key in ("alpha_default",) if kind == "mf-router" else ("tau_default", "alpha_cascade_default"):
            _require_finite_number(config.get(key), f"{name}.{key}")
        calibrated = (
            {"alpha_default": calibration["lre_router_alpha"]} if kind == "mf-router"
            else {"tau_default": calibration["lre_verifier_tau"],
                  "alpha_cascade_default": calibration["lre_cascade_alpha"]}
        )
        for key, value in calibrated.items():
            if config.get(key) != value:
                raise ArtifactValidationError(f"{name}.{key} differs from the calibrated provenance value")

    policy = _json(root / "frugalgpt-policy.json", "frugalgpt-policy.json")
    if calibration["frugalgpt"] != policy:
        raise ArtifactValidationError("FrugalGPT policy differs from the provenance calibration record")
    if set(policy.get("model_ids", [])) != set(EXPECTED_MODEL_PAIR.values()) or len(policy.get("model_ids", [])) != 2:
        raise ArtifactValidationError("FrugalGPT policy model IDs differ from frozen pair")
    for key in ("budget", "objective_quality", "expected_cost"):
        _require_finite_number(policy.get(key), f"frugalgpt-policy.{key}")
    for key in ("thresholds", "quantiles"):
        values = policy.get(key)
        if not isinstance(values, list) or not values:
            raise ArtifactValidationError(f"FrugalGPT policy {key} must be a non-empty list")
        for index, value in enumerate(values):
            _require_finite_number(value, f"frugalgpt-policy.{key}[{index}]")

    strategy = _json(root / "frugalgpt-strategy.json", "frugalgpt-strategy.json")
    budgets = strategy.get("budget")
    if not isinstance(budgets, dict) or not budgets:
        raise ArtifactValidationError("native FrugalGPT strategy must contain a non-empty budget map")
    strategy_matches = [
        item for item in budgets.values()
        if isinstance(item, dict)
        and set(item.get("model_list", [])) == set(policy["model_ids"])
        and item.get("thres_list") == policy["thresholds"]
        and item.get("quantile") == policy["quantiles"]
    ]
    if not strategy_matches:
        raise ArtifactValidationError("native FrugalGPT strategy does not match the calibrated policy")

    return {
        "status": "valid",
        "schema_version": SCHEMA,
        "rows": rows,
        "artifact_files": len(actual_files),
        "artifact_hashes_verified": True,
        "held_out_test_access": False,
        "upstream": upstream,
        "embedding": {"model_id": embedding["model_id"], "revision": embedding["revision"]},
    }
