"""Strict validation for normalized, leakage-aware cascade benchmark corpora."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any, NoReturn

SPLITS = {"train", "validation", "test"}
HEX40 = set("0123456789abcdef")
HEX64 = set("0123456789abcdef")


class CorpusValidationError(ValueError):
    pass


def _fail(message: str) -> NoReturn:
    raise CorpusValidationError(message)


def _is_hex(value: Any, length: int) -> bool:
    return isinstance(value, str) and len(value) == length and set(value.lower()) <= HEX64


def _finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(float(value))


def _load_json(path: Path) -> dict:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise CorpusValidationError(f"cannot read JSON {path}: {exc}") from exc
    if not isinstance(value, dict):
        _fail(f"{path} must contain a JSON object")
    return value


def validate_corpus(manifest_path: str | Path, rows_path: str | Path) -> dict[str, Any]:
    """Validate provenance, split disjointness, outcomes and policy-feature shape.

    The normalized JSONL is expected to keep observed outcomes separate from
    model decision features. This is a structural/leakage guard, not proof that
    a feature was honestly generated; artifact provenance is recorded in the
    manifest and must be independently verified.
    """
    manifest_path, rows_path = Path(manifest_path), Path(rows_path)
    manifest = _load_json(manifest_path)

    if manifest.get("schema_version") != 1:
        _fail("manifest.schema_version must be 1")
    dataset = manifest.get("dataset")
    if not isinstance(dataset, dict):
        _fail("manifest.dataset must be an object")
    if dataset.get("repo") != "withmartian/routerbench":
        _fail("dataset.repo must be withmartian/routerbench")
    if dataset.get("file") != "routerbench_0shot.pkl":
        _fail("dataset.file must be routerbench_0shot.pkl")
    if not _is_hex(dataset.get("revision"), 40):
        _fail("dataset.revision must be a 40-character commit SHA")
    if not _is_hex(dataset.get("sha256"), 64):
        _fail("dataset.sha256 must be a 64-character SHA-256")
    if not isinstance(dataset.get("bytes"), int) or dataset["bytes"] <= 0:
        _fail("dataset.bytes must be a positive integer")

    pair = manifest.get("model_pair")
    if not isinstance(pair, dict):
        _fail("manifest.model_pair must be an object")
    weak, strong = pair.get("weak"), pair.get("strong")
    if not isinstance(weak, str) or not weak or not isinstance(strong, str) or not strong or weak == strong:
        _fail("model_pair must contain distinct non-empty weak and strong IDs")

    split = manifest.get("split")
    if not isinstance(split, dict) or split.get("method") != "eval_name_stratified_prompt_grouped":
        _fail("split.method must be eval_name_stratified_prompt_grouped")
    if split.get("seed") != 42 or split.get("test_fraction") != 0.2 or split.get("validation_fraction_of_train") != 0.1:
        _fail("split policy must match pinned LRE split: seed=42, test=0.2, validation-of-train=0.1")

    provenance = manifest.get("feature_provenance")
    if not isinstance(provenance, dict):
        _fail("feature_provenance is required")
    frugal = provenance.get("frugalgpt_scorer")
    lre = provenance.get("lre")
    if not isinstance(frugal, dict) or frugal.get("training_split") != "train":
        _fail("FrugalGPT scorer provenance must declare training_split=train")
    if not _is_hex(frugal.get("artifact_sha256"), 64):
        _fail("FrugalGPT scorer artifact_sha256 is required")
    if not isinstance(lre, dict) or lre.get("training_split") != "train" or lre.get("calibration_split") != "validation":
        _fail("LRE provenance must declare train-only fitting and validation-only calibration")
    if not isinstance(lre.get("embedding_model"), str) or not lre["embedding_model"]:
        _fail("LRE embedding_model is required")
    if not _is_hex(lre.get("embedding_revision"), 40):
        _fail("LRE embedding_revision must be a pinned 40-character model revision")
    for key in ("router_artifact_sha256", "verifier_artifact_sha256"):
        if not _is_hex(lre.get(key), 64):
            _fail(f"LRE {key} is required")

    rows: list[dict] = []
    with rows_path.open("r", encoding="utf-8") as handle:
        for line_no, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except Exception as exc:
                _fail(f"invalid JSONL at line {line_no}: {exc}")
            if not isinstance(row, dict):
                _fail(f"line {line_no} must be a JSON object")
            rows.append(row)

    if not rows:
        _fail("corpus contains no rows")

    seen_ids: set[str] = set()
    prompt_splits: dict[str, str] = {}
    counts = {name: 0 for name in SPLITS}
    embedding_dim = None
    expected_row_keys = {"query_id", "split", "eval_name", "prompt", "model_pair", "candidates", "decision_features"}
    for index, row in enumerate(rows, 1):
        if set(row) != expected_row_keys:
            _fail(f"row {index} keys must be exactly {sorted(expected_row_keys)}")
        query_id, row_split = row["query_id"], row["split"]
        if not isinstance(query_id, str) or not query_id:
            _fail(f"row {index} query_id must be non-empty")
        if query_id in seen_ids:
            _fail(f"duplicate query_id: {query_id}")
        seen_ids.add(query_id)
        if row_split not in SPLITS:
            _fail(f"row {index} split must be one of {sorted(SPLITS)}")
        counts[row_split] += 1
        if not isinstance(row["eval_name"], str) or not row["eval_name"]:
            _fail(f"row {index} eval_name must be non-empty")
        if not isinstance(row["prompt"], str) or not row["prompt"].strip():
            _fail(f"row {index} prompt must be non-empty")
        prompt_key = hashlib.sha256(" ".join(row["prompt"].casefold().split()).encode()).hexdigest()
        prior_split = prompt_splits.setdefault(prompt_key, row_split)
        if prior_split != row_split:
            _fail(f"identical normalized prompt crosses splits: {query_id}")

        if row["model_pair"] != {"weak": weak, "strong": strong}:
            _fail(f"row {index} model_pair differs from manifest")
        candidates = row["candidates"]
        if not isinstance(candidates, dict) or set(candidates) != {"weak", "strong"}:
            _fail(f"row {index} candidates must contain exactly weak and strong")
        for tier in ("weak", "strong"):
            candidate = candidates[tier]
            if not isinstance(candidate, dict) or set(candidate) != {"model_id", "answer", "quality", "cost"}:
                _fail(f"row {index} candidate {tier} has invalid fields")
            if candidate["model_id"] != pair[tier]:
                _fail(f"row {index} candidate {tier} model_id differs from manifest")
            if (not isinstance(candidate["answer"], str) or not candidate["answer"].strip()
                    or candidate["answer"].strip().casefold() in {"nan", "none", "null", "n/a", "[missing]", "<missing>"}):
                _fail(f"row {index} candidate {tier} answer must be a non-empty recorded response")
            if not _finite_number(candidate["quality"]) or not 0 <= candidate["quality"] <= 1:
                _fail(f"row {index} candidate {tier} quality must be finite in [0,1]")
            if not _finite_number(candidate["cost"]) or candidate["cost"] < 0:
                _fail(f"row {index} candidate {tier} cost must be finite and non-negative")

        features = row["decision_features"]
        if not isinstance(features, dict) or set(features) != {"frugalgpt_scores", "lre_embeddings"}:
            _fail(f"row {index} decision_features must contain only frugalgpt_scores and lre_embeddings")
        scores = features["frugalgpt_scores"]
        if not isinstance(scores, dict) or set(scores) != {"weak", "strong"}:
            _fail(f"row {index} FrugalGPT scores must contain weak and strong predictions only")
        if not all(_finite_number(scores[t]) and 0 <= scores[t] <= 1 for t in ("weak", "strong")):
            _fail(f"row {index} FrugalGPT scores must be finite probabilities in [0,1]")
        embeddings = features["lre_embeddings"]
        if not isinstance(embeddings, dict) or set(embeddings) != {"query", "weak_answer"}:
            _fail(f"row {index} LRE embeddings must contain query and weak_answer only")
        vectors = []
        for name in ("query", "weak_answer"):
            vector = embeddings[name]
            if not isinstance(vector, list) or not vector or not all(_finite_number(v) for v in vector):
                _fail(f"row {index} LRE {name} embedding must be a non-empty finite numeric list")
            vectors.append(vector)
        if len(vectors[0]) != len(vectors[1]):
            _fail(f"row {index} LRE query/answer embedding dimensions differ")
        if embedding_dim is None:
            embedding_dim = len(vectors[0])
        if len(vectors[0]) != embedding_dim:
            _fail(f"row {index} LRE embedding dimension drift")

    if set(name for name, count in counts.items() if count) != SPLITS:
        _fail("corpus must contain train, validation, and test rows")
    expected_counts = split.get("counts")
    if expected_counts is not None and expected_counts != counts:
        _fail(f"split counts differ from manifest: expected {expected_counts}, observed {counts}")

    return {
        "rows": len(rows),
        "split_counts": counts,
        "unique_prompts": len(prompt_splits),
        "embedding_dimension": embedding_dim,
        "model_pair": {"weak": weak, "strong": strong},
        "dataset_sha256": dataset["sha256"],
    }
