"""Fail-closed offline evaluator for frozen RouterBench Phase 3 runs.

This module performs no model inference and never launches providers. It consumes
completed run decisions/traces plus the pinned held-out outcomes, after Phase 2
artifacts have passed their provenance and integrity gate.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

from benchmark.phase2_artifacts import validate_phase2_artifacts
from benchmark.phase2_inputs import EXPECTED_DATASET, EXPECTED_MODEL_PAIR


class EvaluationInputError(ValueError):
    """Raised when held-out evaluation inputs or run records are inconsistent."""


def _read_json(path: Path, label: str) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise EvaluationInputError(f"{label} is missing or invalid JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise EvaluationInputError(f"{label} must be a JSON object")
    return value


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _finite_nonnegative(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value < 0:
        raise EvaluationInputError(f"{label} must be a finite non-negative number")
    return float(value)


def _read_jsonl(path: Path, label: str) -> list[dict[str, Any]]:
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeError) as exc:
        raise EvaluationInputError(f"{label} cannot be read: {exc}") from exc
    rows = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            raise EvaluationInputError(f"{label}:{number} is invalid JSON: {exc}") from exc
        if not isinstance(row, dict):
            raise EvaluationInputError(f"{label}:{number} must be a JSON object")
        rows.append(row)
    return rows


def _load_test_partition(test_manifest_path: str | Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    manifest_path = Path(test_manifest_path)
    manifest = _read_json(manifest_path, "test manifest")
    expected_keys = {
        "schema_version", "dataset", "upstream_lre_commit", "model_pair",
        "partition_scope", "partition_file", "train_validation_manifest_sha256", "rows",
    }
    if set(manifest) != expected_keys:
        raise EvaluationInputError("test manifest has unknown or missing fields")
    if manifest["schema_version"] != "routerbench-test-input-v1":
        raise EvaluationInputError("unsupported test manifest schema")
    if manifest["dataset"] != EXPECTED_DATASET or manifest["model_pair"] != EXPECTED_MODEL_PAIR:
        raise EvaluationInputError("test manifest dataset/model pair differs from frozen inputs")
    if manifest["partition_scope"] != "test_only":
        raise EvaluationInputError("evaluator requires an explicitly test-only manifest")
    if manifest["upstream_lre_commit"] != "0e1bf796e1d9599d33776d5ae5d9f91931df5c88":
        raise EvaluationInputError("test manifest LRE source pin differs from frozen revision")
    linkage = manifest["train_validation_manifest_sha256"]
    if not isinstance(linkage, str) or len(linkage) != 64 or any(c not in "0123456789abcdef" for c in linkage):
        raise EvaluationInputError("test manifest has an invalid train/validation manifest digest")
    file_info = manifest["partition_file"]
    if not isinstance(file_info, dict) or set(file_info) != {"file", "sha256", "rows"}:
        raise EvaluationInputError("test partition file metadata is malformed")
    filename = file_info["file"]
    if not isinstance(filename, str) or Path(filename).name != filename:
        raise EvaluationInputError("test partition filename must be a local basename")
    partition_path = manifest_path.parent / filename
    if partition_path.is_symlink() or not partition_path.is_file() or _sha256(partition_path) != file_info["sha256"]:
        raise EvaluationInputError("test partition is missing, unsafe, or its SHA-256 differs from manifest")
    rows = _read_jsonl(partition_path, "test partition")
    identities = manifest["rows"]
    if not isinstance(identities, list) or not identities:
        raise EvaluationInputError("test manifest must contain a non-empty row identity list")
    expected_by_id = {}
    for item in identities:
        if not isinstance(item, dict) or set(item) != {"query_id", "source_row", "eval_name"}:
            raise EvaluationInputError("test manifest row identity is malformed")
        query_id = item["query_id"]
        source_row = item["source_row"]
        eval_name = item["eval_name"]
        if (not isinstance(query_id, str) or len(query_id) != 64
                or isinstance(source_row, bool) or not isinstance(source_row, int) or source_row < 0
                or not isinstance(eval_name, str) or not eval_name):
            raise EvaluationInputError("test manifest row identity values are invalid")
        if query_id in expected_by_id:
            raise EvaluationInputError("test manifest contains duplicate query IDs")
        expected_by_id[query_id] = (source_row, eval_name)
    expected_ids = set(expected_by_id)
    observed_ids = [row.get("query_id") for row in rows]
    if len(rows) != file_info["rows"] or len(observed_ids) != len(set(observed_ids)):
        raise EvaluationInputError("test partition row count or query IDs are invalid")
    if set(observed_ids) != set(expected_ids) or len(observed_ids) != len(expected_ids):
        raise EvaluationInputError("test partition query IDs differ from its frozen manifest")
    for row in rows:
        if row.get("split") != "test":
            raise EvaluationInputError("test partition contains a non-test row")
        source_row = row.get("source_row")
        eval_name = row.get("eval_name")
        prompt = row.get("prompt")
        if (isinstance(source_row, bool) or not isinstance(source_row, int) or source_row < 0
                or not isinstance(eval_name, str) or not eval_name
                or not isinstance(prompt, str) or not prompt.strip()):
            raise EvaluationInputError("test row has invalid immutable source identity or prompt")
        normalized_prompt = " ".join(prompt.casefold().split())
        prompt_hash = hashlib.sha256(normalized_prompt.encode("utf-8")).hexdigest()
        derived_id = hashlib.sha256(
            f"{EXPECTED_DATASET['sha256']}:{source_row}:{prompt_hash}".encode("utf-8")
        ).hexdigest()
        if row["query_id"] != derived_id or expected_by_id[row["query_id"]] != (source_row, eval_name):
            raise EvaluationInputError("test row identity is not derived from the pinned source and manifest")
        if row.get("model_pair") != EXPECTED_MODEL_PAIR:
            raise EvaluationInputError("test row model pair differs from the frozen candidate pair")
        candidates = row.get("candidates")
        if not isinstance(candidates, dict) or set(candidates) != {"weak", "strong"}:
            raise EvaluationInputError("test row has an invalid candidate map")
        for tier in ("weak", "strong"):
            candidate = candidates[tier]
            if not isinstance(candidate, dict) or candidate.get("model_id") != EXPECTED_MODEL_PAIR[tier]:
                raise EvaluationInputError(f"test row has invalid {tier} candidate metadata")
            answer = candidate.get("answer")
            if not isinstance(answer, str) or not answer.strip():
                raise EvaluationInputError(f"test row has missing/empty {tier} candidate answer")
            quality = candidate.get("quality")
            if isinstance(quality, bool) or not isinstance(quality, (int, float)) or not math.isfinite(quality) or not 0 <= quality <= 1:
                raise EvaluationInputError(f"test row has invalid {tier} quality outcome")
            _finite_nonnegative(candidate.get("cost"), f"{tier} candidate cost")
    return rows, manifest


def _index_run_records(run_records: list[dict[str, Any]], expected_ids: set[str]) -> dict[str, dict[str, Any]]:
    indexed = {}
    required = {"query_id", "status", "calls", "answer_model_id"}
    for record in run_records:
        if not isinstance(record, dict) or set(record) != required:
            raise EvaluationInputError("each run record must contain exactly query_id, status, calls and answer_model_id")
        query_id = record["query_id"]
        if not isinstance(query_id, str) or query_id in indexed:
            raise EvaluationInputError("run records contain a missing or duplicate query_id")
        if record["status"] != "completed":
            raise EvaluationInputError(f"run {query_id} did not complete successfully")
        calls = record["calls"]
        if not isinstance(calls, list) or not calls:
            raise EvaluationInputError(f"run {query_id} has an invalid calls trace")
        called_model_ids = []
        for call in calls:
            if not isinstance(call, dict) or set(call) != {"model_id", "actual_cost"}:
                raise EvaluationInputError(f"run {query_id} contains a malformed model-call trace")
            model_id = call["model_id"]
            if not isinstance(model_id, str) or model_id not in EXPECTED_MODEL_PAIR.values():
                raise EvaluationInputError(f"run {query_id} called a model outside the frozen pair")
            _finite_nonnegative(call["actual_cost"], f"run {query_id} actual call cost")
            called_model_ids.append(model_id)
        if record["answer_model_id"] not in called_model_ids:
            raise EvaluationInputError(f"run {query_id} answer source was not among its model calls")
        indexed[query_id] = record
    if set(indexed) != expected_ids:
        raise EvaluationInputError("run-record query IDs do not exactly cover the held-out test partition")
    return indexed


def evaluate_held_out(
    artifact_dir: str | Path,
    test_manifest_path: str | Path,
    run_records: list[dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate already-completed held-out runs; never invokes a model/provider."""
    artifact_validation = validate_phase2_artifacts(artifact_dir)
    if artifact_validation.get("status") != "valid" or not artifact_validation.get("artifact_hashes_verified"):
        raise EvaluationInputError("Phase 2 artifacts did not pass the required integrity gate")

    artifact_root = Path(artifact_dir)
    provenance = _read_json(artifact_root / "provenance.json", "Phase 2 provenance")
    rows, test_manifest = _load_test_partition(test_manifest_path)
    if test_manifest["train_validation_manifest_sha256"] != provenance["input"]["manifest_sha256"]:
        raise EvaluationInputError("test manifest is not linked to the validated Phase 2 training inputs")

    indexed_runs = _index_run_records(run_records, {row["query_id"] for row in rows})
    selected_candidate_reference_quality, observed_cost, strong_call_count = [], [], 0
    weak_quality, weak_cost, strong_quality, strong_cost = [], [], [], []
    for row in rows:
        candidates = row["candidates"]
        weak_quality.append(float(candidates["weak"]["quality"]))
        weak_cost.append(float(candidates["weak"]["cost"]))
        strong_quality.append(float(candidates["strong"]["quality"]))
        strong_cost.append(float(candidates["strong"]["cost"]))
        record = indexed_runs[row["query_id"]]
        calls = record["calls"]
        try:
            call_cost = math.fsum(float(call["actual_cost"]) for call in calls)
        except OverflowError as exc:
            raise EvaluationInputError(f"run {row['query_id']} cumulative actual cost overflowed") from exc
        if not math.isfinite(call_cost):
            raise EvaluationInputError(f"run {row['query_id']} cumulative actual cost is not finite")
        observed_cost.append(call_cost)
        answer_tier = "weak" if record["answer_model_id"] == EXPECTED_MODEL_PAIR["weak"] else "strong"
        selected_candidate_reference_quality.append(float(candidates[answer_tier]["quality"]))
        strong_call_count += int(any(call["model_id"] == EXPECTED_MODEL_PAIR["strong"] for call in calls))

    count = len(rows)

    def mean(values: list[float], label: str) -> float:
        try:
            value = math.fsum(values) / count
        except OverflowError as exc:
            raise EvaluationInputError(f"{label} aggregation overflowed") from exc
        if not math.isfinite(value):
            raise EvaluationInputError(f"{label} aggregation is not finite")
        return value

    weak_mean_quality = mean(weak_quality, "weak baseline quality")
    weak_mean_cost = mean(weak_cost, "weak baseline cost")
    strong_mean_quality = mean(strong_quality, "strong baseline quality")
    strong_baseline_cost = mean(strong_cost, "strong baseline cost")
    selected_candidate_reference_mean_quality = mean(selected_candidate_reference_quality, "observed quality")
    observed_mean_cost = mean(observed_cost, "observed cost")
    selected_candidate_reference_quality_retention = selected_candidate_reference_mean_quality / strong_mean_quality if strong_mean_quality else None
    cost_savings = (
        (strong_baseline_cost - observed_mean_cost) / strong_baseline_cost
        if strong_baseline_cost else None
    )
    for label, value in (("quality retention", selected_candidate_reference_quality_retention), ("cost savings", cost_savings)):
        if value is not None and not math.isfinite(value):
            raise EvaluationInputError(f"{label} metric is not finite")

    result = {
        "status": "evaluated",
        "evidence_scope": "observed_provider_call_costs_and_trace_decisions_joined_to_historical_candidate_outcomes",
        "rows": count,
        "dataset_sha256": EXPECTED_DATASET["sha256"],
        "phase2_artifacts_validated": True,
        "generated_answer_quality_status": "not_measured_run_record_contains_no_generated_answer_or_quality_judgment",
        "artifact_hashes_verified": True,
        "metrics": {
            "selected_candidate_reference_mean_quality": selected_candidate_reference_mean_quality,
            "mean_cost": observed_mean_cost,
            "strong_model_call_rate": strong_call_count / count,
            "weak_only_baseline": {"reference_mean_quality": weak_mean_quality, "mean_cost": weak_mean_cost},
            "strong_only_baseline": {"reference_mean_quality": strong_mean_quality, "mean_cost": strong_baseline_cost},
            "selected_candidate_reference_quality_retention_vs_strong": selected_candidate_reference_quality_retention,
            "cost_savings_vs_recorded_strong_candidate_cost_baseline": cost_savings,
        },
    }
    return result
