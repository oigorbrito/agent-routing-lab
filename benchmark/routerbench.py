"""Pinned RouterBench 0-shot ingestion and deterministic split reproduction."""
from __future__ import annotations
import ast, hashlib, math, json
from pathlib import Path
from typing import Any
import numpy as np
import pandas as pd

DATASET_REPO = "withmartian/routerbench"
DATASET_REVISION = "a4dcf98b60f1faf85c572ee5f20cc0069ca0501a"
DATASET_FILE = "routerbench_0shot.pkl"
DATASET_SHA256 = "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d"
DATASET_BYTES = 99_567_659
WEAK_MODEL = "mistralai/mistral-7b-chat"
STRONG_MODEL = "gpt-4-1106-preview"
EXPECTED_SOURCE_ROWS = 36_497
EXPECTED_NORMALIZED_ROWS = 36_494
EXPECTED_EXCLUDED_QUERY_IDS = frozenset({
    "9155ce77539ce55fddae91f18602103c5039f6c9844960e00a5f0be76db68811",
    "cea78b970fdb68923f06d472610701f75d15961fbf969efe9dc32e97283b9c2b",
    "8748add60945f117d087d5945279f1ddad4dd77d0538b00d86fcb6fcc1c56f55",
})

class RouterBenchPreflightError(ValueError):
    pass

def stratified_split(groups: np.ndarray, test_frac: float, seed: int):
    """Exact copy of LRE routing.embeddings.stratified_split at its pinned commit."""
    rng = np.random.default_rng(seed)
    test_mask = np.zeros(len(groups), dtype=bool)
    for group in np.unique(groups):
        indices = np.flatnonzero(groups == group)
        rng.shuffle(indices)
        n_test = max(1, int(round(len(indices) * test_frac))) if len(indices) > 1 else 0
        test_mask[indices[:n_test]] = True
    return np.flatnonzero(~test_mask), np.flatnonzero(test_mask)

def split_indices(groups: np.ndarray, prompts: list[str]):
    """Reproduce LRE's stratified split, then co-locate duplicate prompts.

    Any prompt group spanning partitions is moved wholly to its majority split;
    ties prefer test, then validation, then train. This minimally perturbs the
    upstream split while preventing exact-prompt leakage. The resulting LRE
    models must be retrained on these adjusted partitions.
    """
    trainval_idx, test_idx = stratified_split(groups, 0.2, 42)
    train_rel, validation_rel = stratified_split(groups[trainval_idx], 0.1, 43)
    initial = np.full(len(groups), "", dtype=object)
    initial[trainval_idx[train_rel]] = "train"
    initial[trainval_idx[validation_rel]] = "validation"
    initial[test_idx] = "test"

    prompt_groups: dict[str, list[int]] = {}
    for index, prompt in enumerate(prompts):
        key = hashlib.sha256(_normalized_prompt(prompt).encode("utf-8")).hexdigest()
        prompt_groups.setdefault(key, []).append(index)

    original_counts = {name: int(np.sum(initial == name))
                       for name in ("train", "validation", "test")}
    priority = {"train": 0, "validation": 1, "test": 2}
    reassigned_groups = []
    reassigned_rows = 0
    for key, indices in prompt_groups.items():
        if len({str(initial[index]) for index in indices}) <= 1:
            continue
        counts = {name: sum(initial[index] == name for index in indices)
                  for name in ("train", "validation", "test")}
        destination = max(counts, key=lambda name: (counts[name], priority[name]))
        moved = sum(initial[index] != destination for index in indices)
        for index in indices:
            initial[index] = destination
        reassigned_rows += moved
        reassigned_groups.append({
            "prompt_sha256": key,
            "original_split_counts": counts,
            "assigned_split": destination,
            "rows_reassigned": moved,
        })

    result = {name: np.flatnonzero(initial == name)
              for name in ("train", "validation", "test")}
    diagnostics = {
        "initial_counts": original_counts,
        "prompt_groups_reassigned": len(reassigned_groups),
        "rows_reassigned": reassigned_rows,
        "reassigned_groups": reassigned_groups,
    }
    return result, diagnostics

def unwrap_response(raw: Any) -> str:
    """Match the pinned LRE replay backend's parsing of RouterBench response cells."""
    if isinstance(raw, (list, tuple)):
        return "\n\n".join(str(item) for item in raw)
    text = str(raw)
    if text.startswith(("['", '["')) and text.endswith(("']", '"]')):
        try:
            parsed = ast.literal_eval(text)
        except (ValueError, SyntaxError):
            return text
        if isinstance(parsed, (list, tuple)):
            return "\n\n".join(str(item) for item in parsed)
    return text

def _normalized_prompt(prompt: str) -> str:
    return " ".join(prompt.casefold().split())


def _usable_candidate_answer(answer: str) -> bool:
    """Reject empty or serialized-missing candidate responses before partitioning."""
    return bool(answer.strip()) and answer.strip().casefold() not in {
        "nan", "none", "null", "n/a", "[missing]", "<missing>"
    }

def _query_id(original_position: int, prompt: str) -> str:
    prompt_hash = hashlib.sha256(_normalized_prompt(prompt).encode("utf-8")).hexdigest()
    return hashlib.sha256(f"{DATASET_SHA256}:{original_position}:{prompt_hash}".encode()).hexdigest()

def prepare_rows(frame: pd.DataFrame):
    """Normalize both model outcomes and produce stable split IDs from source rows."""
    required = {"prompt", "eval_name", f"{WEAK_MODEL}|model_response", f"{STRONG_MODEL}|model_response",
                WEAK_MODEL, f"{WEAK_MODEL}|total_cost", STRONG_MODEL, f"{STRONG_MODEL}|total_cost"}
    missing = sorted(required - set(frame.columns))
    if missing:
        raise RouterBenchPreflightError(f"RouterBench schema missing required columns: {missing}")
    numeric = frame[[WEAK_MODEL, f"{WEAK_MODEL}|total_cost", STRONG_MODEL, f"{STRONG_MODEL}|total_cost"]].apply(
        pd.to_numeric, errors="coerce")
    keep = numeric.notna().all(axis=1).to_numpy()
    original_positions = np.flatnonzero(keep)
    selected = frame.loc[keep].copy()
    outcomes = numeric.loc[keep]
    if selected.empty:
        raise RouterBenchPreflightError("no rows contain complete outcomes for the frozen model pair")
    if len(selected) != EXPECTED_SOURCE_ROWS:
        raise RouterBenchPreflightError(
            f"selected source row count differs from pinned artifact: expected {EXPECTED_SOURCE_ROWS}, got {len(selected)}"
        )
    groups = selected["eval_name"].astype(str).to_numpy()
    prompts_for_split = selected["prompt"].astype(str).tolist()
    splits, split_diagnostics = split_indices(groups, prompts_for_split)
    row_split = {int(index): name for name, indices in splits.items() for index in indices.tolist()}
    rows: list = []
    prompt_split: dict = {}
    cross_split_duplicates: set = set()
    missing_response_cells = {"weak": 0, "strong": 0}
    empty_response_cells = {"weak": 0, "strong": 0}
    excluded_rows = []
    for selected_position, (_, source_row) in enumerate(selected.iterrows()):
        prompt = str(source_row["prompt"])
        if not prompt.strip() or prompt.casefold() == "nan":
            raise RouterBenchPreflightError(f"missing prompt at source row {int(original_positions[selected_position])}")
        split_name = row_split[selected_position]
        prompt_key = hashlib.sha256(_normalized_prompt(prompt).encode()).hexdigest()
        prior = prompt_split.setdefault(prompt_key, split_name)
        if prior != split_name:
            cross_split_duplicates.add(prompt_key)
        weak_quality = float(outcomes.iloc[selected_position][WEAK_MODEL])
        weak_cost = float(outcomes.iloc[selected_position][f"{WEAK_MODEL}|total_cost"])
        strong_quality = float(outcomes.iloc[selected_position][STRONG_MODEL])
        strong_cost = float(outcomes.iloc[selected_position][f"{STRONG_MODEL}|total_cost"])
        for tier, quality, cost in (("weak", weak_quality, weak_cost), ("strong", strong_quality, strong_cost)):
            if not math.isfinite(quality) or not 0 <= quality <= 1:
                raise RouterBenchPreflightError(f"{tier} quality outside [0,1] at selected row {selected_position}: {quality}")
            if not math.isfinite(cost) or cost < 0:
                raise RouterBenchPreflightError(f"{tier} cost invalid at selected row {selected_position}: {cost}")
        weak_answer = unwrap_response(source_row[f"{WEAK_MODEL}|model_response"])
        strong_answer = unwrap_response(source_row[f"{STRONG_MODEL}|model_response"])
        # Match the pinned LRE replay backend exactly: NaN response cells are
        # stringified as "nan" and remain in the same split rather than being
        # silently dropped. Count them so later evaluation can report them.
        missing_response_cells["weak"] += int(weak_answer.casefold() == "nan")
        missing_response_cells["strong"] += int(strong_answer.casefold() == "nan")
        empty_response_cells["weak"] += int(not weak_answer.strip())
        empty_response_cells["strong"] += int(not strong_answer.strip())
        original_position = int(original_positions[selected_position])
        query_id = _query_id(original_position, prompt)
        invalid_tiers = [
            tier for tier, answer in (("weak", weak_answer), ("strong", strong_answer))
            if not _usable_candidate_answer(answer)
        ]
        if invalid_tiers:
            excluded_rows.append({
                "query_id": query_id,
                "source_row": original_position,
                "split": split_name,
                "reason": "missing_or_empty_candidate_answer",
                "tiers": invalid_tiers,
            })
            continue
        rows.append({
            "query_id": query_id,
            "source_row": original_position,
            "split": split_name,
            "eval_name": str(source_row["eval_name"]),
            "prompt": prompt,
            "model_pair": {"weak": WEAK_MODEL, "strong": STRONG_MODEL},
            "candidates": {
                "weak": {"model_id": WEAK_MODEL, "answer": weak_answer, "quality": weak_quality, "cost": weak_cost},
                "strong": {"model_id": STRONG_MODEL, "answer": strong_answer, "quality": strong_quality, "cost": strong_cost},
            },
        })
    observed_excluded_ids = {item["query_id"] for item in excluded_rows}
    if observed_excluded_ids != EXPECTED_EXCLUDED_QUERY_IDS:
        raise RouterBenchPreflightError(
            "candidate-answer exclusion set differs from the pinned RouterBench audit: "
            f"expected {sorted(EXPECTED_EXCLUDED_QUERY_IDS)}, got {sorted(observed_excluded_ids)}"
        )
    if any(item["split"] != "train" for item in excluded_rows):
        raise RouterBenchPreflightError("incomplete candidate answers are no longer confined to train; review split policy")
    if cross_split_duplicates:
        raise RouterBenchPreflightError(
            f"{len(cross_split_duplicates)} normalized prompts occur across different splits; "
            "group/deduplicate them and retrain LRE rather than accepting split leakage")
    counts = {name: sum(row["split"] == name for row in rows) for name in ("train", "validation", "test")}
    if len(rows) != EXPECTED_NORMALIZED_ROWS:
        raise RouterBenchPreflightError(
            f"complete normalized row count differs from pinned audit: expected {EXPECTED_NORMALIZED_ROWS}, got {len(rows)}"
        )
    if any(counts[name] == 0 for name in ("train", "validation", "test")):
        raise RouterBenchPreflightError(f"prompt grouping produced an empty partition: {counts}")
    manifest = {
        "schema_version": "routerbench-split-manifest-v1",
        "dataset": {"repo": DATASET_REPO, "revision": DATASET_REVISION, "file": DATASET_FILE,
                    "sha256": DATASET_SHA256, "bytes": DATASET_BYTES},
        "upstream_lre_commit": "0e1bf796e1d9599d33776d5ae5d9f91931df5c88",
        "model_pair": {"weak": WEAK_MODEL, "strong": STRONG_MODEL},
        "split": {"method": "eval_name_stratified_prompt_grouped", "test_fraction": 0.2, "seed": 42,
                  "validation_fraction_of_train": 0.1, "validation_seed": 43,
                  "counts": counts, "prompt_cross_split_duplicates": 0,
                  "excluded_incomplete_candidate_rows": len(excluded_rows),
                  "missing_response_cells": missing_response_cells,
                  "empty_response_cells": empty_response_cells,
                  "duplicate_prompt_adjustment": split_diagnostics},
        "excluded_rows": excluded_rows,
        "rows": {name: [{"query_id": row["query_id"], "source_row": row["source_row"], "eval_name": row["eval_name"]}
                        for row in rows if row["split"] == name] for name in ("train", "validation", "test")},
    }
    return rows, manifest

def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")


def write_partition_artifacts(
    rows: list[dict[str, Any]], manifest: dict[str, Any], output_dir: str | Path
) -> dict[str, str]:
    """Persist physically separate train, validation and test inputs.

    The Phase 2 manifest intentionally contains no test row IDs, outcomes,
    test file path or test file hash. The evaluator receives a separate
    test-only manifest. The complete manifest remains available for audit,
    but is not an input to the train-only process.
    """
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    expected = manifest.get("rows", {})
    if set(expected) != {"train", "validation", "test"}:
        raise RouterBenchPreflightError("full split manifest must contain train, validation and test rows")

    partition_paths: dict[str, Path] = {}
    partition_hashes: dict[str, str] = {}
    partition_counts: dict[str, int] = {}
    all_partition_ids: set[str] = set()
    for split_name in ("train", "validation", "test"):
        partition = [row for row in rows if row.get("split") == split_name]
        actual_ids = [str(row.get("query_id", "")) for row in partition]
        expected_ids = [str(item["query_id"]) for item in expected[split_name]]
        if not actual_ids or len(actual_ids) != len(set(actual_ids)):
            raise RouterBenchPreflightError(f"{split_name} partition is empty or has duplicate query IDs")
        if set(actual_ids) != set(expected_ids) or len(actual_ids) != len(expected_ids):
            raise RouterBenchPreflightError(f"{split_name} partition does not match the frozen split manifest")
        if all_partition_ids.intersection(actual_ids):
            raise RouterBenchPreflightError("query IDs overlap across frozen partitions")
        all_partition_ids.update(actual_ids)
        path = output_dir / f"routerbench-{split_name}.jsonl"
        _write_jsonl(path, partition)
        partition_paths[split_name] = path
        partition_hashes[split_name] = _sha256_file(path)
        partition_counts[split_name] = len(partition)

    if len(all_partition_ids) != len(rows):
        raise RouterBenchPreflightError("rows contain an unknown split or duplicate query IDs")

    train_validation = {
        "schema_version": "routerbench-train-validation-input-v1",
        "dataset": manifest["dataset"],
        "upstream_lre_commit": manifest["upstream_lre_commit"],
        "model_pair": manifest["model_pair"],
        "split": {
            "method": manifest["split"]["method"],
            "seed": manifest["split"]["seed"],
            "validation_seed": manifest["split"]["validation_seed"],
            "validation_fraction_of_train": manifest["split"]["validation_fraction_of_train"],
            "prompt_cross_split_duplicates": manifest["split"]["prompt_cross_split_duplicates"],
            "counts": {"train": partition_counts["train"], "validation": partition_counts["validation"]},
        },
        "partition_scope": "train_validation_only",
        "partition_files": {
            name: {"file": partition_paths[name].name, "sha256": partition_hashes[name],
                   "rows": partition_counts[name]}
            for name in ("train", "validation")
        },
        "rows": {name: expected[name] for name in ("train", "validation")},
    }
    train_validation_path = output_dir / "routerbench-train-validation-manifest.json"
    train_validation_path.write_text(json.dumps(train_validation, indent=2), encoding="utf-8")
    train_validation_hash = _sha256_file(train_validation_path)

    test_manifest = {
        "schema_version": "routerbench-test-input-v1",
        "dataset": manifest["dataset"],
        "upstream_lre_commit": manifest["upstream_lre_commit"],
        "model_pair": manifest["model_pair"],
        "partition_scope": "test_only",
        "partition_file": {"file": partition_paths["test"].name, "sha256": partition_hashes["test"],
                           "rows": partition_counts["test"]},
        "train_validation_manifest_sha256": train_validation_hash,
        "rows": expected["test"],
    }
    test_manifest_path = output_dir / "routerbench-test-manifest.json"
    test_manifest_path.write_text(json.dumps(test_manifest, indent=2), encoding="utf-8")
    return {
        "train_rows_path": str(partition_paths["train"]),
        "validation_rows_path": str(partition_paths["validation"]),
        "test_rows_path": str(partition_paths["test"]),
        "train_validation_manifest_path": str(train_validation_path),
        "test_manifest_path": str(test_manifest_path),
        "train_sha256": partition_hashes["train"],
        "validation_sha256": partition_hashes["validation"],
        "test_sha256": partition_hashes["test"],
    }


def provision(input_path: str | Path, output_dir: str | Path):
    input_path, output_dir = Path(input_path), Path(output_dir)
    digest = hashlib.sha256(input_path.read_bytes()).hexdigest()
    if digest != DATASET_SHA256:
        raise RouterBenchPreflightError(f"dataset SHA-256 mismatch: expected {DATASET_SHA256}, got {digest}")
    if input_path.stat().st_size != DATASET_BYTES:
        raise RouterBenchPreflightError(f"dataset byte-size mismatch: expected {DATASET_BYTES}, got {input_path.stat().st_size}")
    try:
        frame = pd.read_pickle(input_path)
    except Exception as exc:
        raise RouterBenchPreflightError(f"pinned RouterBench pickle could not be loaded: {exc}") from exc
    if not isinstance(frame, pd.DataFrame):
        raise RouterBenchPreflightError(f"expected pandas DataFrame, got {type(frame).__name__}")
    rows, manifest = prepare_rows(frame)
    output_dir.mkdir(parents=True, exist_ok=True)
    rows_path = output_dir / "routerbench-0shot-normalized.jsonl"
    _write_jsonl(rows_path, rows)
    manifest_path = output_dir / "routerbench-split-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    partitions = write_partition_artifacts(rows, manifest, output_dir)
    return {"status": "provisioned", "source_rows": len(frame), "normalized_rows": len(rows),
            "split_counts": manifest["split"]["counts"], "rows_path": str(rows_path),
            "manifest_path": str(manifest_path), "dataset_sha256": digest, **partitions}
