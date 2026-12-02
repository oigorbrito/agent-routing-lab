"""Thin data adapter for native FrugalGPT optimizer on graded RouterBench outcomes."""
from __future__ import annotations

from itertools import permutations
from typing import Callable, Mapping, Sequence

import numpy as np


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
    """Enumerate native LLMChain's two permutations and call native optimizer.optimize."""
    if not np.isfinite(budget) or budget <= 0:
        raise FrugalGPTCalibrationError("budget must be a finite positive value")
    candidates = []
    for order in permutations(model_ids, 2):
        quality, cumulative_cost, distance = build_optimizer_matrices(
            order, quality_by_model, cost_by_model, scores_by_model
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
