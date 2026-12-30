"""Thin data adapter for native FrugalGPT optimizer on graded RouterBench outcomes."""
from __future__ import annotations

from typing import Callable, Mapping, Sequence

import numpy as np

from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR


class FrugalGPTCalibrationError(ValueError):
    pass


def frugalgpt_binary_score_labels(quality: Sequence[float], threshold: float = 0.5) -> list[int]:
    """Convert RouterBench graded quality to the binary labels expected by native Score."""
    values = np.asarray(quality, dtype=float)
    if values.ndim != 1 or not np.isfinite(values).all() or ((values < 0) | (values > 1)).any():
        raise FrugalGPTCalibrationError("quality labels must be a finite 1-D vector in [0,1]")
    return (values >= threshold).astype(int).tolist()


def build_optimizer_matrices(
    chain_order: Sequence[str],
    quality_by_model: Mapping[str, Sequence[float]],
    cost_by_model: Mapping[str, Sequence[float]],
    scores_by_model: Mapping[str, Sequence[float]],
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Build the native FrugalGPT optimizer's L/C/d matrices from held-out rows.

    L is the recorded continuous quality; C is cumulative observed spend along
    the chain; d is 1 minus the train-only scorer's predicted probability.
    """
    if len(chain_order) != 2 or len(set(chain_order)) != 2:
        raise FrugalGPTCalibrationError("RouterBench calibration requires exactly two distinct model IDs")
    vectors = []
    for model in chain_order:
        for source, mapping in (("quality", quality_by_model), ("cost", cost_by_model), ("score", scores_by_model)):
            if model not in mapping:
                raise FrugalGPTCalibrationError(f"missing {source} vector for model {model}")
            vector = np.asarray(mapping[model], dtype=float)
            if vector.ndim != 1 or not np.isfinite(vector).all():
                raise FrugalGPTCalibrationError(f"{source} vector for {model} must be finite and one-dimensional")
            if source in ("quality", "score") and ((vector < 0) | (vector > 1)).any():
                raise FrugalGPTCalibrationError(f"{source} vector for {model} must be in [0,1]")
            if source == "cost" and (vector < 0).any():
                raise FrugalGPTCalibrationError(f"cost vector for {model} must be non-negative")
            vectors.append(vector)
    lengths = {len(v) for v in vectors}
    if len(lengths) != 1 or next(iter(lengths)) == 0:
        raise FrugalGPTCalibrationError("all model outcome and score vectors must have the same non-zero length")

    quality = np.column_stack([np.asarray(quality_by_model[m], dtype=float) for m in chain_order])
    raw_cost = np.column_stack([np.asarray(cost_by_model[m], dtype=float) for m in chain_order])
    cumulative_cost = np.cumsum(raw_cost, axis=1)
    distance = np.column_stack([1.0 - np.asarray(scores_by_model[m], dtype=float) for m in chain_order])
    return quality, cumulative_cost, distance


def _expected_policy_cost(cumulative_cost: np.ndarray, distance: np.ndarray, thresholds: Sequence[float]) -> float:
    active = np.ones(cumulative_cost.shape[0], dtype=bool)
    total = 0.0
    for index in range(cumulative_cost.shape[1]):
        if index == cumulative_cost.shape[1] - 1:
            selected = active
        else:
            selected = active & (distance[:, index] < float(thresholds[index]))
        total += float(cumulative_cost[selected, index].sum())
        active &= ~selected
    return total / cumulative_cost.shape[0]


def calibrate_native_frugalgpt_policy(
    *,
    model_ids: Sequence[str],
    quality_by_model: Mapping[str, Sequence[float]],
    cost_by_model: Mapping[str, Sequence[float]],
    scores_by_model: Mapping[str, Sequence[float]],
    budget: float,
    optimizer: Callable,
) -> dict:
    """Calibrate the frozen canonical weak-to-strong order with native optimizer.optimize."""
    if not np.isfinite(budget) or budget <= 0:
        raise FrugalGPTCalibrationError("budget must be a finite positive value")
    candidates = []
    canonical_order = tuple(EXPECTED_MODEL_PAIR.values())
    order = tuple(model_ids)
    if order != canonical_order:
        raise FrugalGPTCalibrationError(
            "RouterBench calibration model_ids must match the frozen weak-to-strong model pair"
        )
    for candidate_order in (order,):
        quality, cumulative_cost, distance = build_optimizer_matrices(
            candidate_order, quality_by_model, cost_by_model, scores_by_model
        )
        objective, thresholds, quantiles = optimizer(quality, cumulative_cost, distance, budget)
        if thresholds is None or quantiles is None or len(thresholds) == 0 or len(quantiles) == 0 or not np.isfinite(objective) or objective < -100:
            continue
        expected_cost = _expected_policy_cost(cumulative_cost, distance, thresholds)
        candidates.append({
            "model_ids": list(order),
            "thresholds": [float(value) for value in thresholds],
            "quantiles": [float(value) for value in quantiles],
            "objective_quality": float(objective),
            "expected_cost": float(expected_cost),
            "budget": float(budget),
        })
    if not candidates:
        raise FrugalGPTCalibrationError("native FrugalGPT optimizer found no feasible two-model chain")
    return max(candidates, key=lambda item: (item["objective_quality"], -item["expected_cost"]))


def configure_native_llmchain(chain, policy: Mapping, strategy_path: str | None = None) -> None:
    """Populate and persist an upstream LLMChain instance without replacing predict()."""
    chain.setbudget(budget=float(policy["budget"]))
    chain.model_ids = list(policy["model_ids"])
    chain.thres = list(policy["thresholds"])
    chain.quantile = list(policy["quantiles"])
    if strategy_path is None:
        chain.savestrategy()
    else:
        chain.savestrategy(strategy_path)


def native_score_training_config(
    *, epochs: int = 1, batch_size: int = 32, max_length: int = 128, seed: int = 2024,
) -> dict:
    """Return the bounded CPU profile for the pinned native DistilBERT scorer."""
    for name, value in (("epochs", epochs), ("batch_size", batch_size), ("max_length", max_length), ("seed", seed)):
        if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
            raise FrugalGPTCalibrationError(f"{name} must be a positive integer")
    if epochs > 1 or batch_size > 32 or max_length > 128:
        raise FrugalGPTCalibrationError(
            "epochs, batch_size and max_length exceed the bounded CPU profile (1, 32, 128)"
        )
    return {
        "architecture": "distilbert-base-uncased",
        "epochs": epochs,
        "per_device_train_batch_size": batch_size,
        "per_device_eval_batch_size": max(32, batch_size * 2),
        "max_length": max_length,
        "warmup_ratio": 0.1,
        "weight_decay": 0.01,
        "native_internal_validation_fraction": 0.2,
        "seed": seed,
        "selection_metric": "eval_accuracy",
    }


def train_native_frugalgpt_scorer(
    score,
    train_texts: Sequence[str],
    train_labels: Sequence[int],
    *,
    output_dir: str,
    epochs: int = 1,
    batch_size: int = 32,
    max_length: int = 128,
    seed: int = 2024,
):
    """Call the pinned native Score.train with a scoped CPU-budget override.

    The upstream Score.train implementation, model construction, IMDbDataset,
    Trainer, compute_metrics, save and prediction interfaces remain authoritative.
    Only its TrainingArguments resource values and tokenizer truncation ceiling
    are overridden for this bounded train-only run; both patches are restored
    even if upstream training raises.
    """
    import math
    from pathlib import Path
    from transformers import set_seed

    config = native_score_training_config(
        epochs=epochs, batch_size=batch_size, max_length=max_length, seed=seed,
    )
    if getattr(score, "score_type", None) != "DistilBert":
        raise FrugalGPTCalibrationError(
            "the bounded RouterBench profile is pinned to native FrugalGPT DistilBert Score"
        )
    if getattr(score, "test_size", None) != config["native_internal_validation_fraction"]:
        raise FrugalGPTCalibrationError(
            "native Score.test_size must match the recorded 0.2 train-only internal validation fraction"
        )
    if len(train_texts) != len(train_labels) or len(train_texts) < 10:
        raise FrugalGPTCalibrationError("scorer training texts and labels must be aligned and contain at least 10 rows")
    labels = [int(value) for value in train_labels]
    if set(labels) != {0, 1}:
        raise FrugalGPTCalibrationError("scorer training labels must contain both binary classes")

    scoring = __import__("importlib").import_module("FrugalGPT.scoring")
    original_training_arguments = scoring.TrainingArguments
    original_tokenizer = score.tokenizer
    internal_validation_rows = math.ceil(score.test_size * len(train_texts))
    internal_train_rows = len(train_texts) - internal_validation_rows
    steps_per_epoch = math.ceil(internal_train_rows / batch_size)
    config["warmup_steps"] = max(1, math.ceil(steps_per_epoch * epochs * config["warmup_ratio"]))

    class BoundedTokenizer:
        def __init__(self, tokenizer):
            self._tokenizer = tokenizer

        def __call__(self, *args, **kwargs):
            requested = kwargs.get("max_length", max_length)
            kwargs["max_length"] = min(requested, max_length)
            return self._tokenizer(*args, **kwargs)

        def __getattr__(self, name):
            return getattr(self._tokenizer, name)

    def bounded_training_arguments(*args, **kwargs):
        # Return the original Transformers class so Trainer can pickle its
        # TrainingArguments instance when saving checkpoints. A local subclass
        # has a non-importable qualified name and fails during torch.save().
        kwargs.update({
            "output_dir": str(Path(output_dir)),
            "num_train_epochs": epochs,
            "per_device_train_batch_size": batch_size,
            "per_device_eval_batch_size": config["per_device_eval_batch_size"],
            "warmup_steps": config["warmup_steps"],
            "warmup_ratio": 0.0,
            "save_total_limit": 2,
            "report_to": [],
            "logging_steps": 100,
            "fp16": False,
            "dataloader_num_workers": 0,
        })
        return original_training_arguments(*args, **kwargs)

    set_seed(seed)
    score.tokenizer = BoundedTokenizer(original_tokenizer)
    scoring.TrainingArguments = bounded_training_arguments
    try:
        native_model = score.train(train_texts, labels)
        trainer = score.trainer
        train_log = next(
            (entry for entry in reversed(trainer.state.log_history) if "train_runtime" in entry),
            None,
        )
        if train_log is None:
            raise FrugalGPTCalibrationError("native Score.train did not report completed training metrics")
        train_metrics = {
            str(key): float(value)
            for key, value in train_log.items()
            if isinstance(value, (int, float)) and not isinstance(value, bool)
            and np.isfinite(value)
        }
        internal_validation = trainer.evaluate()
        # Trainer's TrainOutput is retained by state/log history; use the
        # trainer state for stable step/epoch evidence and runtime metrics.
        train_metrics.setdefault("train_steps", float(trainer.state.global_step))
        train_metrics.setdefault("epoch", float(trainer.state.epoch or 0.0))
        return native_model, {
            "config": config,
            "training": train_metrics,
            "internal_validation": {
                str(key): float(value)
                for key, value in internal_validation.items()
                if isinstance(value, (int, float)) and not isinstance(value, bool)
                and np.isfinite(value)
            },
        }
    finally:
        scoring.TrainingArguments = original_training_arguments
        score.tokenizer = original_tokenizer


def frugalgpt_validation_metrics(labels: Sequence[int], scores: Sequence[float]) -> dict:
    """Measure native scorer discrimination and Brier skill on external validation only."""
    raw_labels = np.asarray(labels)
    probabilities = np.asarray(scores, dtype=float)
    if raw_labels.ndim != 1 or probabilities.shape != raw_labels.shape or len(raw_labels) == 0:
        raise FrugalGPTCalibrationError("validation labels and scores must be aligned non-empty vectors")
    if not np.isin(raw_labels, [0, 1]).all():
        raise FrugalGPTCalibrationError("validation labels must be binary")
    y = raw_labels.astype(int)
    if set(np.unique(y).tolist()) != {0, 1}:
        raise FrugalGPTCalibrationError("external validation must contain both binary quality classes")
    if not np.isfinite(probabilities).all() or ((probabilities < 0) | (probabilities > 1)).any():
        raise FrugalGPTCalibrationError("validation scorer probabilities must be finite and in [0,1]")

    # Rank-based AUC with average ranks for tied probabilities; this keeps the
    # offline gate independent of scikit-learn and provider/training packages.
    order = np.argsort(probabilities, kind="mergesort")
    ranks = np.empty(len(probabilities), dtype=float)
    cursor = 0
    while cursor < len(order):
        end = cursor + 1
        while end < len(order) and probabilities[order[end]] == probabilities[order[cursor]]:
            end += 1
        average_rank = ((cursor + 1) + end) / 2.0
        ranks[order[cursor:end]] = average_rank
        cursor = end
    positive_count = int(np.sum(y == 1))
    negative_count = int(np.sum(y == 0))
    auc = float(
        (np.sum(ranks[y == 1]) - positive_count * (positive_count + 1) / 2)
        / (positive_count * negative_count)
    )
    brier = float(np.mean((probabilities - y) ** 2))
    prevalence = float(np.mean(y))
    baseline_brier = prevalence * (1.0 - prevalence)
    brier_skill = 1.0 - brier / baseline_brier
    return {
        "roc_auc": auc,
        "brier_score": brier,
        "brier_skill_vs_prevalence": float(brier_skill),
        "positive_rate": prevalence,
    }
