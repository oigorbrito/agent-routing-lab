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
SCHEMA = "routerbench-phase2-artifacts-v2"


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

    score_config = training["frugalgpt_score"]
    if score_config.get("architecture") != "distilbert-base-uncased":
        raise ArtifactValidationError("FrugalGPT scorer architecture differs from the pinned native profile")
    for key in ("epochs", "per_device_train_batch_size", "per_device_eval_batch_size", "max_length", "seed", "warmup_steps"):
        value = score_config.get(key)
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise ArtifactValidationError(f"frugalgpt_score.{key} must be a positive integer")
    if (
        score_config["epochs"] > 1
        or score_config["per_device_train_batch_size"] > 32
        or score_config["max_length"] > 128
        or score_config["seed"] != 2024
        or score_config["per_device_eval_batch_size"] != max(32, score_config["per_device_train_batch_size"] * 2)
    ):
        raise ArtifactValidationError("FrugalGPT scorer resource bounds or seed differ from the approved CPU profile")
    for key, expected in (("warmup_ratio", 0.1), ("weight_decay", 0.01),
                          ("native_internal_validation_fraction", 0.2)):
        _require_finite_number(score_config.get(key), f"frugalgpt_score.{key}")
        if score_config[key] != expected:
            raise ArtifactValidationError(f"frugalgpt_score.{key} differs from the frozen training profile")
    internal_validation_rows = math.ceil(score_config["native_internal_validation_fraction"] * rows["train"])
    internal_train_rows = rows["train"] - internal_validation_rows
    expected_steps = math.ceil(internal_train_rows / score_config["per_device_train_batch_size"])
    expected_warmup_steps = max(1, math.ceil(expected_steps * score_config["epochs"] * score_config["warmup_ratio"]))
    if score_config["warmup_steps"] != expected_warmup_steps:
        raise ArtifactValidationError("FrugalGPT warmup_steps do not match the train-only row/batch profile")
    if score_config.get("selection_metric") != "eval_accuracy":
        raise ArtifactValidationError("FrugalGPT scorer best-checkpoint selection metric is not eval_accuracy")
    for key in ("training_metrics_by_candidate", "validation_metrics_by_candidate"):
        values = score_config.get(key)
        if not isinstance(values, dict) or set(values) != set(EXPECTED_MODEL_PAIR.values()):
            raise ArtifactValidationError(f"frugalgpt_score.{key} must cover exactly the frozen model pair")
    for model_id in EXPECTED_MODEL_PAIR.values():
        training_metrics = score_config["training_metrics_by_candidate"][model_id]
        validation_metrics = score_config["validation_metrics_by_candidate"][model_id]
        if not isinstance(training_metrics, dict) or not isinstance(validation_metrics, dict):
            raise ArtifactValidationError(f"FrugalGPT scorer metrics are malformed for {model_id}")
        train_metrics = training_metrics.get("training")
        internal_metrics = training_metrics.get("internal_validation")
        if not isinstance(train_metrics, dict) or not isinstance(internal_metrics, dict):
            raise ArtifactValidationError(f"FrugalGPT Trainer metrics are incomplete for {model_id}")
        for key in ("train_runtime", "train_steps_per_second", "train_loss"):
            _require_finite_number(train_metrics.get(key), f"{model_id}.training.{key}")
        if (
            train_metrics["train_runtime"] <= 0
            or train_metrics["train_steps_per_second"] <= 0
            or train_metrics["train_loss"] < 0
        ):
            raise ArtifactValidationError(f"FrugalGPT training metrics are invalid for {model_id}")
        _require_finite_number(internal_metrics.get("eval_accuracy"), f"{model_id}.internal_validation.eval_accuracy")
        if not 0 <= internal_metrics["eval_accuracy"] <= 1:
            raise ArtifactValidationError(f"FrugalGPT internal validation accuracy is invalid for {model_id}")
        for key in ("roc_auc", "brier_score", "brier_skill_vs_prevalence", "positive_rate"):
            _require_finite_number(validation_metrics.get(key), f"{model_id}.validation.{key}")
        if validation_metrics["roc_auc"] <= 0.5 or validation_metrics["brier_skill_vs_prevalence"] <= 0:
            raise ArtifactValidationError(f"FrugalGPT scorer did not beat validation baselines for {model_id}")
        if (
            not 0 < validation_metrics["positive_rate"] < 1
            or not 0 <= validation_metrics["brier_score"] <= 1
            or not 0.5 < validation_metrics["roc_auc"] <= 1
        ):
            raise ArtifactValidationError(f"FrugalGPT validation metrics are out of range for {model_id}")
        baseline_brier = validation_metrics["positive_rate"] * (1 - validation_metrics["positive_rate"])
        expected_skill = 1 - validation_metrics["brier_score"] / baseline_brier
        if abs(validation_metrics["brier_skill_vs_prevalence"] - expected_skill) > 1e-6:
            raise ArtifactValidationError(f"FrugalGPT Brier skill is inconsistent with validation metrics for {model_id}")

    calibration = provenance.get("calibration")
    if not isinstance(calibration, dict) or not isinstance(calibration.get("frugalgpt"), dict):
        raise ArtifactValidationError("calibration metadata is incomplete")
    for key in (
        "lre_router_alpha", "lre_cascade_alpha", "lre_verifier_tau", "quality_retention",
        "lre_reference_quality", "lre_router_validation_quality", "lre_router_quality_floor",
        "lre_cascade_validation_quality", "lre_cascade_quality_floor",
    ):
        _require_finite_number(calibration.get(key), f"calibration.{key}")
    if not 0 < calibration["quality_retention"] <= 1:
        raise ArtifactValidationError("calibration.quality_retention must be in (0, 1]")
    for key in (
        "lre_reference_quality", "lre_router_validation_quality", "lre_router_quality_floor",
        "lre_cascade_validation_quality", "lre_cascade_quality_floor",
        "lre_router_alpha", "lre_cascade_alpha", "lre_verifier_tau",
    ):
        if not 0 <= calibration[key] <= 1:
            raise ArtifactValidationError(f"calibration.{key} must be in [0, 1]")
    expected_lre_floor = calibration["lre_reference_quality"] * calibration["quality_retention"]
    for floor_key in ("lre_router_quality_floor", "lre_cascade_quality_floor"):
        if calibration[floor_key] != expected_lre_floor:
            raise ArtifactValidationError(f"{floor_key} is inconsistent with the LRE validation reference")
    for quality_key, floor_key in (
        ("lre_router_validation_quality", "lre_router_quality_floor"),
        ("lre_cascade_validation_quality", "lre_cascade_quality_floor"),
    ):
        if calibration[quality_key] < calibration[floor_key]:
            raise ArtifactValidationError(f"{quality_key} fails its validation quality-retention floor")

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
    for key in ("budget", "objective_quality", "expected_cost", "quality_reference",
                "quality_floor", "quality_retention_target"):
        _require_finite_number(policy.get(key), f"frugalgpt-policy.{key}")
    if (
        not 0 <= policy["objective_quality"] <= 1
        or not 0 <= policy["quality_reference"] <= 1
        or not 0 <= policy["quality_floor"] <= 1
        or policy["budget"] < 0
        or policy["expected_cost"] < 0
    ):
        raise ArtifactValidationError("FrugalGPT policy quality/cost values are out of range")
    if policy["quality_retention_target"] != calibration["quality_retention"]:
        raise ArtifactValidationError("FrugalGPT policy quality-retention target differs from provenance")
    if policy["quality_floor"] != policy["quality_reference"] * policy["quality_retention_target"]:
        raise ArtifactValidationError("FrugalGPT policy quality floor is inconsistent with its reference")
    if policy["objective_quality"] < policy["quality_floor"]:
        raise ArtifactValidationError("FrugalGPT policy fails its validation quality-retention floor")
    if policy["expected_cost"] > policy["budget"]:
        raise ArtifactValidationError("FrugalGPT policy exceeds its calibrated budget")
    for key in ("thresholds", "quantiles"):
        values = policy.get(key)
        if not isinstance(values, list) or not values:
            raise ArtifactValidationError(f"FrugalGPT policy {key} must be a non-empty list")
        for index, value in enumerate(values):
            _require_finite_number(value, f"frugalgpt-policy.{key}[{index}]")
            if key == "thresholds" and not 0 <= value <= 1:
                raise ArtifactValidationError(f"FrugalGPT policy thresholds[{index}] must be in [0, 1]")
            if key == "quantiles" and not 1e-5 <= value <= 1 - 1e-5:
                raise ArtifactValidationError(
                    f"FrugalGPT policy quantiles[{index}] must be in [1e-5, 1-1e-5]"
                )

    strategy = _json(root / "frugalgpt-strategy.json", "frugalgpt-strategy.json")
    budgets = strategy.get("budget")
    if not isinstance(budgets, dict) or not budgets:
        raise ArtifactValidationError("native FrugalGPT strategy must contain a non-empty budget map")
    budget_key = str(policy["budget"])
    strategy_item = budgets.get(budget_key)
    if not isinstance(strategy_item, dict):
        raise ArtifactValidationError(
            f"native FrugalGPT strategy is missing the exact calibrated budget key {budget_key!r}"
        )
    if strategy_item.get("model_list") != policy["model_ids"]:
        raise ArtifactValidationError(
            "native FrugalGPT strategy model order differs from the calibrated policy"
        )
    if (
        strategy_item.get("thres_list") != policy["thresholds"]
        or strategy_item.get("quantile") != policy["quantiles"]
    ):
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
