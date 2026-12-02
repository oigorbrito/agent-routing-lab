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
EXPECTED_COUNTS = {"train": 26_275, "validation": 2_924, "test": 7_298}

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

def split_indices(groups: np.ndarray):
    trainval_idx, test_idx = stratified_split(groups, 0.2, 42)
    train_rel, validation_rel = stratified_split(groups[trainval_idx], 0.1, 43)
    return {"train": trainval_idx[train_rel], "validation": trainval_idx[validation_rel], "test": test_idx}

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
    splits = split_indices(selected["eval_name"].astype(str).to_numpy())
    row_split = {int(index): name for name, indices in splits.items() for index in indices.tolist()}
    rows, prompt_split, cross_split_duplicates = [], {}, set()
    missing_response_cells = {"weak": 0, "strong": 0}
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
        if not weak_answer.strip():
            raise RouterBenchPreflightError(f"empty weak answer at selected row {selected_position}")
        if not strong_answer.strip():
            raise RouterBenchPreflightError(f"empty strong answer at selected row {selected_position}")
        missing_response_cells["weak"] += int(weak_answer.casefold() == "nan")
        missing_response_cells["strong"] += int(strong_answer.casefold() == "nan")
        original_position = int(original_positions[selected_position])
        rows.append({
            "query_id": _query_id(original_position, prompt),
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
    if cross_split_duplicates:
        raise RouterBenchPreflightError(
            f"{len(cross_split_duplicates)} normalized prompts occur across different splits; "
            "group/deduplicate them and retrain LRE rather than accepting split leakage")
    counts = {name: sum(row["split"] == name for row in rows) for name in ("train", "validation", "test")}
    if counts != EXPECTED_COUNTS:
        raise RouterBenchPreflightError(f"split counts differ from pinned LRE artifacts: expected {EXPECTED_COUNTS}, got {counts}")
    manifest = {
        "schema_version": "routerbench-split-manifest-v1",
        "dataset": {"repo": DATASET_REPO, "revision": DATASET_REVISION, "file": DATASET_FILE,
                    "sha256": DATASET_SHA256, "bytes": DATASET_BYTES},
        "upstream_lre_commit": "0e1bf796e1d9599d33776d5ae5d9f91931df5c88",
        "model_pair": {"weak": WEAK_MODEL, "strong": STRONG_MODEL},
        "split": {"method": "eval_name_stratified", "test_fraction": 0.2, "seed": 42,
                  "validation_fraction_of_train": 0.1, "validation_seed": 43,
                  "counts": counts, "prompt_cross_split_duplicates": 0,
                  "missing_response_cells": missing_response_cells},
        "rows": {name: [{"query_id": row["query_id"], "source_row": row["source_row"], "eval_name": row["eval_name"]}
                        for row in rows if row["split"] == name] for name in ("train", "validation", "test")},
    }
    return rows, manifest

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
    with rows_path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n")
    manifest_path = output_dir / "routerbench-split-manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return {"status": "provisioned", "source_rows": len(frame), "normalized_rows": len(rows),
            "split_counts": manifest["split"]["counts"], "rows_path": str(rows_path),
            "manifest_path": str(manifest_path), "dataset_sha256": digest}
