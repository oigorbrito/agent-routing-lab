#!/usr/bin/env python3
"""Phase 2 only: train native policies from isolated train/validation partitions.

This process accepts no test-partition argument and never opens the full split
manifest, test manifest, test JSONL, or held-out outcomes. It calls the pinned
LRE lower-level trainers directly (never their test-evaluating CLI wrappers)
and retains FrugalGPT's native Score.train/optimizer/LLMChain interfaces.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import shutil
import sys
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from benchmark.phase2_inputs import is_usable_candidate_answer
FRUGAL_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
LRE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"
EMBED_MODEL_ID = "sentence-transformers/all-MiniLM-L6-v2"
EMBED_MODEL_REVISION = "119db08db89d1ebea18d6ca349f22ef21052e0d5"


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_tree(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): sha256_file(path)
        for path in sorted(directory.rglob("*"))
        if path.is_file() and path.name != "provenance.json"
        and not any(part.startswith(".") for part in path.relative_to(directory).parts)
    }


def verify_commit(repository: Path, expected: str) -> None:
    actual = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != expected:
        raise RuntimeError(
            f"upstream checkout mismatch at {repository}: expected {expected}, got {actual}"
        )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--train-rows", type=Path, required=True)
    parser.add_argument("--validation-rows", type=Path, required=True)
    parser.add_argument("--manifest", type=Path, required=True,
                        help="train/validation-only manifest; not the full split manifest")
    parser.add_argument("--frugalgpt-src", type=Path, required=True)
    parser.add_argument("--lre-root", type=Path, required=True)
    parser.add_argument("--embed-model-path", type=Path, required=True,
                        help="local Hugging Face snapshot directory pinned to the recorded revision")
    parser.add_argument("--embed-model-manifest", type=Path, required=True,
                        help="file-level hash manifest for the pinned local embedding snapshot")
    parser.add_argument("--artifacts-dir", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--rank", type=int, default=64)
    parser.add_argument("--router-epochs", type=int, default=60)
    parser.add_argument("--verifier-hidden", type=int, default=256)
    parser.add_argument("--verifier-epochs", type=int, default=40)
    parser.add_argument("--quality-retention", type=float, default=0.95)
    parser.add_argument("--budgets", type=int, default=21)
    parser.add_argument("--grid-n", type=int, default=21)
    parser.add_argument("--frugalgpt-epochs", type=int, default=1)
    parser.add_argument("--frugalgpt-batch-size", type=int, default=32)
    parser.add_argument("--frugalgpt-max-length", type=int, default=128)
    return parser.parse_args()


def load_rows(path: Path, expected_split: str) -> list[dict[str, Any]]:
    rows = []
    with path.open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict) or row.get("split") != expected_split:
                raise ValueError(f"{path}:{line_number} is not a {expected_split} row")
            rows.append(row)
    if not rows:
        raise ValueError(f"{expected_split} partition is empty: {path}")
    return rows


def arrays(rows: list[dict[str, Any]], expected_pair: tuple[str, str]):
    prompts = [str(row["prompt"]) for row in rows]
    groups = np.asarray([str(row["eval_name"]) for row in rows])
    quality = np.asarray([
        [float(row["candidates"]["weak"]["quality"]),
         float(row["candidates"]["strong"]["quality"])]
        for row in rows
    ], dtype=float)
    costs = np.asarray([
        [float(row["candidates"]["weak"]["cost"]),
         float(row["candidates"]["strong"]["cost"])]
        for row in rows
    ], dtype=float)
    for row in rows:
        pair = row.get("model_pair", {})
        if (pair.get("weak"), pair.get("strong")) != expected_pair:
            raise ValueError("partition row model pair differs from the frozen manifest")
        if row["candidates"]["weak"].get("model_id") != expected_pair[0]:
            raise ValueError("weak candidate model ID differs from manifest")
        if row["candidates"]["strong"].get("model_id") != expected_pair[1]:
            raise ValueError("strong candidate model ID differs from manifest")
    if not np.isfinite(quality).all() or ((quality < 0) | (quality > 1)).any():
        raise ValueError("quality outcomes must be finite and in [0,1]")
    if not np.isfinite(costs).all() or (costs < 0).any():
        raise ValueError("cost outcomes must be finite and non-negative")
    if any(not prompt.strip() for prompt in prompts):
        raise ValueError("empty prompt in training input")
    for row in rows:
        for tier in ("weak", "strong"):
            answer = str(row["candidates"][tier]["answer"])
            if not is_usable_candidate_answer(answer):
                raise ValueError(
                    f"missing {tier} candidate answer at query_id={row['query_id']}; "
                    "resolve response completeness before training"
                )
    return prompts, groups, quality, costs


def grid_axes(values: np.ndarray, count: int) -> np.ndarray:
    quantiles = np.quantile(values, np.linspace(0.0, 1.0, count))
    return np.unique(np.round(np.concatenate([[0.0, 1.0], quantiles]), 6))


def batch_predict_score(scorer: Any, model: Any, texts: list[str], torch: Any, max_length: int = 256) -> np.ndarray:
    model.eval()
    scores: list[float] = []
    for start in range(0, len(texts), 16):
        encoded = scorer.tokenizer(
            texts[start:start + 16], return_tensors="pt",
            truncation=True, padding=True, max_length=max_length,
        )
        encoded = {key: value.to(model.device) for key, value in encoded.items()}
        with torch.no_grad():
            logits = model(**encoded).logits
            probabilities = torch.softmax(logits, dim=-1)[:, 1]
        scores.extend(probabilities.detach().cpu().tolist())
    result = np.asarray(scores, dtype=float)
    if result.shape != (len(texts),) or not np.isfinite(result).all():
        raise RuntimeError("native FrugalGPT scorer returned invalid validation predictions")
    return result


def main() -> int:
    args = parse_args()
    from benchmark.phase2_inputs import validate_embedding_snapshot, validate_training_inputs

    args.train_rows = args.train_rows.resolve()
    args.validation_rows = args.validation_rows.resolve()
    args.manifest = args.manifest.resolve()
    args.frugalgpt_src = args.frugalgpt_src.resolve()
    args.lre_root = args.lre_root.resolve()
    args.embed_model_path = args.embed_model_path.resolve()
    args.embed_model_manifest = args.embed_model_manifest.resolve()
    args.artifacts_dir = args.artifacts_dir.resolve()
    if not 0.0 < args.quality_retention <= 1.0:
        raise SystemExit("--quality-retention must be in (0, 1]")
    if args.budgets < 2 or args.grid_n < 2:
        raise SystemExit("--budgets and --grid-n must both be at least 2")
    if min(args.frugalgpt_epochs, args.frugalgpt_batch_size, args.frugalgpt_max_length) < 1:
        raise SystemExit("FrugalGPT epochs, batch size and max length must be positive")
    from benchmark.frugalgpt_training import native_score_training_config
    try:
        native_score_training_config(
            epochs=args.frugalgpt_epochs,
            batch_size=args.frugalgpt_batch_size,
            max_length=args.frugalgpt_max_length,
            seed=2024,
        )
    except ValueError as exc:
        raise SystemExit(str(exc)) from exc

    input_provenance = validate_training_inputs(
        args.train_rows, args.validation_rows, args.manifest
    )
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    pair = (manifest["model_pair"]["weak"], manifest["model_pair"]["strong"])
    if args.embed_model_path.name != EMBED_MODEL_REVISION or not args.embed_model_path.is_dir():
        raise SystemExit(
            "embedding snapshot must be a local directory whose final path component is "
            f"the pinned revision {EMBED_MODEL_REVISION}"
        )
    embedding_snapshot = validate_embedding_snapshot(
        args.embed_model_path, args.embed_model_manifest
    )
    embedding_snapshot_files = embedding_snapshot["files"]
    embedding_snapshot_digest = embedding_snapshot["tree_sha256"]
    if not (args.frugalgpt_src / "FrugalGPT" / "scoring.py").is_file():
        raise SystemExit("pinned FrugalGPT scoring.py was not found")
    if not (args.lre_root / "routing" / "learned.py").is_file():
        raise SystemExit("pinned LRE routing/learned.py was not found")
    verify_commit(args.frugalgpt_src.parent, FRUGAL_COMMIT)
    verify_commit(args.lre_root, LRE_COMMIT)
    if args.artifacts_dir.exists() and any(args.artifacts_dir.iterdir()):
        raise SystemExit(f"refusing to overwrite non-empty artifact directory: {args.artifacts_dir}")

    train_rows = load_rows(args.train_rows, "train")
    validation_rows = load_rows(args.validation_rows, "validation")
    train_prompts, train_groups, train_quality, train_costs = arrays(train_rows, pair)
    val_prompts, val_groups, val_quality, val_costs = arrays(validation_rows, pair)
    train_ids = {str(row["query_id"]) for row in train_rows}
    val_ids = {str(row["query_id"]) for row in validation_rows}
    if train_ids.intersection(val_ids):
        raise SystemExit("train/validation query ID overlap detected")

    # The LRE native dataset is constructed from train/validation rows only.
    sys.path.insert(0, str(args.lre_root))
    from routing.data import RoutingDataset
    from routing.embeddings import embed_corpus
    from routing.learned import MFParams, auc_score, preference_labels, train_mf
    from routing.verifier import VerifierParams, train_verifier_head, verifier_features
    from routing.metrics import evaluate_at, sweep
    from routing.routers import AlwaysStrong
    from routing.cascade import grid_sweep, pick_operating_point

    def native_dataset(prompts, groups, quality, costs):
        return RoutingDataset(
            prompts=prompts, eval_names=groups, model_names=pair,
            quality=quality, cost=costs, weak_idx=0, strong_idx=1,
        )

    train_ds = native_dataset(train_prompts, train_groups, train_quality, train_costs)
    val_ds = native_dataset(val_prompts, val_groups, val_quality, val_costs)
    router_train_y = preference_labels(train_ds)
    router_val_y = preference_labels(val_ds)
    verifier_val_binary = val_quality[:, 0] >= 0.5
    if len(np.unique(router_train_y)) < 2 or len(np.unique(router_val_y)) < 2:
        raise SystemExit("LRE router train and validation partitions each require both preference classes")
    if len(np.unique(verifier_val_binary)) < 2:
        raise SystemExit("LRE verifier validation partition requires both binary quality classes")
    if len(np.unique(train_quality[:, 0] >= 0.5)) < 2:
        raise SystemExit("LRE verifier training partition requires both binary quality classes")

    args.artifacts_dir.mkdir(parents=True, exist_ok=True)
    cache_dir = args.artifacts_dir / "embedding-cache"
    embed_model = str(args.embed_model_path)
    prompt_vecs = embed_corpus(
        train_prompts + val_prompts, model_name=embed_model,
        cache_dir=cache_dir, tag="phase2-prompts",
    )
    n_train = len(train_prompts)
    train_prompt_vecs, val_prompt_vecs = prompt_vecs[:n_train], prompt_vecs[n_train:]

    router_params, router_info = train_mf(
        train_prompt_vecs, router_train_y, val_prompt_vecs, router_val_y,
        embed_model=embed_model, rank=args.rank, epochs=args.router_epochs, seed=args.seed,
    )
    from routing.learned import LearnedRouter
    from routing.metrics import evaluate_at as evaluate_router_at
    from routing.metrics import sweep as router_sweep
    from routing.metrics import RoutePoint
    router_val_probs = router_params.predict(val_prompt_vecs)
    router_points = router_sweep(
        LearnedRouter(router_params, vecs=val_prompt_vecs), val_ds,
        grid_axes(router_val_probs, args.grid_n),
    )
    always_strong = evaluate_router_at(AlwaysStrong(), val_ds, 0.5)
    eligible_router = [
        point for point in router_points
        if point.mean_quality >= args.quality_retention * always_strong.mean_quality
    ]
    if not eligible_router:
        raise SystemExit("LRE router calibration has no validation operating point that meets quality retention")
    chosen_router = min(eligible_router, key=lambda point: point.cost_per_query)
    alpha_default = float(chosen_router.threshold)

    train_answers = [str(row["candidates"]["weak"]["answer"]) for row in train_rows]
    val_answers = [str(row["candidates"]["weak"]["answer"]) for row in validation_rows]
    answer_vecs = embed_corpus(
        train_answers + val_answers, model_name=embed_model,
        cache_dir=cache_dir, tag="phase2-weak-answers",
    )
    train_answer_vecs, val_answer_vecs = answer_vecs[:n_train], answer_vecs[n_train:]
    train_verifier_x = verifier_features(train_prompt_vecs, train_answer_vecs)
    val_verifier_x = verifier_features(val_prompt_vecs, val_answer_vecs)
    verifier_params, verifier_info = train_verifier_head(
        train_verifier_x, train_quality[:, 0],
        val_verifier_x, val_quality[:, 0],
        embed_model=embed_model, hidden=args.verifier_hidden,
        epochs=args.verifier_epochs, seed=args.seed,
    )
    val_verifier_scores = verifier_params.score(val_prompt_vecs, val_answer_vecs)
    cascade_points = grid_sweep(
        val_ds, router_val_probs, val_verifier_scores,
        grid_axes(router_val_probs, args.grid_n),
        grid_axes(val_verifier_scores, args.grid_n),
    )
    chosen_cascade = pick_operating_point(
        cascade_points, always_strong.mean_quality, args.quality_retention
    )
    lre_quality_floor = args.quality_retention * always_strong.mean_quality
    if chosen_cascade.mean_quality < lre_quality_floor:
        raise SystemExit("LRE cascade calibration failed the validation quality-retention gate")

    router_dir = args.artifacts_dir / "lre-router"
    verifier_dir = args.artifacts_dir / "lre-verifier"
    common_config = {
        "weak_model": pair[0], "strong_model": pair[1],
        "seed": args.seed, "quality_retention_target": args.quality_retention,
        "split": {"train": len(train_rows), "val": len(validation_rows)},
        "train_validation_manifest_sha256": input_provenance["manifest_sha256"],
        "train_partition_sha256": input_provenance["partition_sha256"]["train"],
        "validation_partition_sha256": input_provenance["partition_sha256"]["validation"],
        "embed_model_id": EMBED_MODEL_ID,
        "embed_model_revision": EMBED_MODEL_REVISION,
    }
    router_params.save(router_dir, extra_config={
        **common_config, "kind": "mf-router", "alpha_default": alpha_default,
        "rank": router_info["rank"], "best_epoch": router_info["best_epoch"],
        "val_auc": router_info["best_val_auc"],
    })
    verifier_params.save(verifier_dir, extra_config={
        **common_config, "kind": "cascade-verifier",
        "tau_default": float(chosen_cascade.tau),
        "alpha_cascade_default": float(chosen_cascade.alpha),
        "hidden": verifier_info["hidden"], "best_epoch": verifier_info["best_epoch"],
        "val_auc": verifier_info["best_val_auc"],
    })

    # Load only the native policy submodule before importing Score. At the
    # pinned upstream revision, FrugalGPT/__init__.py eagerly imports
    # LLMCascade -> llmvanilla -> service.modelservice, which imports optional
    # provider SDKs and reads provider configuration at module import time.
    # The training path needs the unchanged Score/optimizer/LLMChain modules,
    # not those provider integrations. Reuse the adapter's package shim so
    # native submodules load without executing the unrelated package initializer.
    sys.path.insert(0, str(args.frugalgpt_src))
    from adapters.frugalgpt.llmchain import _load_native_llmchain
    _load_native_llmchain()
    from transformers import set_seed
    import torch
    Score = importlib.import_module("FrugalGPT.scoring").Score
    optimizer_module = importlib.import_module("FrugalGPT.optimizer")
    from benchmark.frugalgpt_training import (
        calibrate_native_frugalgpt_policy, configure_native_llmchain,
        train_native_frugalgpt_scorer, frugalgpt_validation_metrics,
    )

    scorer_root = args.artifacts_dir / "frugalgpt-scorers"
    scorer_root.mkdir(parents=True, exist_ok=True)
    val_scores: dict[str, np.ndarray] = {}
    scorer_training_metrics: dict[str, dict[str, Any]] = {}
    scorer_validation_metrics: dict[str, dict[str, float]] = {}
    for index, model_id in enumerate(pair):
        set_seed(2024)
        train_texts = [
            f"{row['prompt']}\n\n{row['candidates']['weak' if index == 0 else 'strong']['answer']}"
            for row in train_rows
        ]
        val_texts = [
            f"{row['prompt']}\n\n{row['candidates']['weak' if index == 0 else 'strong']['answer']}"
            for row in validation_rows
        ]
        train_labels = (train_quality[:, index] >= 0.5).astype(int).tolist()
        if len(set(train_labels)) < 2 or min(train_labels.count(0), train_labels.count(1)) < 2:
            raise SystemExit(f"FrugalGPT scorer for {model_id} needs at least two examples of each class in train")
        scorer = Score(test_size=0.2)
        model_dir = scorer_root / f"candidate-{index}"
        model_dir.mkdir(parents=True, exist_ok=True)
        previous_cwd = Path.cwd()
        try:
            os.chdir(model_dir)
            native_model, native_metrics = train_native_frugalgpt_scorer(
                scorer, train_texts, train_labels,
                output_dir=str(model_dir / "trainer"),
                epochs=args.frugalgpt_epochs,
                batch_size=args.frugalgpt_batch_size,
                max_length=args.frugalgpt_max_length,
                seed=2024,
            )
        finally:
            os.chdir(previous_cwd)
        native_model.eval()
        scorer.save(str(model_dir / "model"))
        # Trainer checkpoints are transient training state, not deployable artifacts.
        shutil.rmtree(model_dir / "trainer", ignore_errors=True)
        shutil.rmtree(model_dir / "logs", ignore_errors=True)
        val_scores[model_id] = batch_predict_score(
            scorer, native_model, val_texts, torch, max_length=args.frugalgpt_max_length
        )
        validation_labels = (val_quality[:, index] >= 0.5).astype(int)
        validation_metrics = frugalgpt_validation_metrics(validation_labels, val_scores[model_id])
        if validation_metrics["roc_auc"] <= 0.5 or validation_metrics["brier_skill_vs_prevalence"] <= 0.0:
            raise SystemExit(
                f"FrugalGPT scorer for {model_id} failed external validation: "
                f"AUC={validation_metrics['roc_auc']:.4f}, "
                f"Brier skill={validation_metrics['brier_skill_vs_prevalence']:.4f}"
            )
        scorer_training_metrics[model_id] = native_metrics
        scorer_validation_metrics[model_id] = validation_metrics
        del train_texts, val_texts, train_labels, scorer, native_model

    # FrugalGPT's native optimizer sees validation outcomes and validation-only
    # scorer predictions. It never receives test rows or test outcomes.
    quality_by_model = {pair[i]: val_quality[:, i] for i in range(2)}
    cost_by_model = {pair[i]: val_costs[:, i] for i in range(2)}
    mean_weak_cost = float(val_costs[:, 0].mean())
    mean_full_cost = float(val_costs.sum(axis=1).mean())
    if mean_full_cost <= mean_weak_cost:
        raise SystemExit("FrugalGPT validation calibration is degenerate: strong tier adds no mean cost")
    policies = []
    for budget in np.linspace(max(mean_weak_cost, 1e-12), mean_full_cost, max(2, args.budgets)):
        policy = calibrate_native_frugalgpt_policy(
            model_ids=pair, quality_by_model=quality_by_model,
            cost_by_model=cost_by_model, scores_by_model=val_scores,
            budget=float(budget),
            optimizer=lambda quality, cumulative_cost, distance, value:
                optimizer_module.optimize(quality, cumulative_cost, distance, budget=float(value)),
        )
        policies.append(policy)
    target_quality = args.quality_retention * float(val_quality[:, 1].mean())
    eligible = [policy for policy in policies if policy["objective_quality"] >= target_quality]
    if not eligible:
        raise SystemExit("FrugalGPT calibration has no validation policy that meets quality retention")
    chosen_frugal = min(eligible, key=lambda policy: policy["expected_cost"])
    chosen_frugal["quality_reference"] = float(val_quality[:, 1].mean())
    chosen_frugal["quality_floor"] = float(target_quality)
    chosen_frugal["quality_retention_target"] = float(args.quality_retention)
    frugal_policy_path = args.artifacts_dir / "frugalgpt-policy.json"
    frugal_policy_path.write_text(json.dumps(chosen_frugal, indent=2), encoding="utf-8")
    native_chain = _load_native_llmchain()(metric="em", L_max=2)
    configure_native_llmchain(
        native_chain, chosen_frugal, str(args.artifacts_dir / "frugalgpt-strategy.json")
    )

    final_snapshot_files = hash_tree(args.embed_model_path)
    if final_snapshot_files != embedding_snapshot_files:
        raise RuntimeError("pinned embedding snapshot changed during Phase 2 preparation")

    provenance = {
        "schema_version": "routerbench-phase2-artifacts-v1",
        "phase": "training_and_artifact_preparation",
        "dataset": manifest["dataset"],
        "model_pair": {"weak": pair[0], "strong": pair[1]},
        "upstream": {"frugalgpt_commit": FRUGAL_COMMIT, "llm_routing_engine_commit": LRE_COMMIT},
        "embedding": {"model_id": EMBED_MODEL_ID, "revision": EMBED_MODEL_REVISION,
                      "local_snapshot": str(args.embed_model_path),
                      "snapshot_tree_sha256": embedding_snapshot_digest,
                      "manifest_sha256": sha256_file(args.embed_model_manifest)},
        "input": input_provenance,
                "rows": {"train": len(train_rows), "validation": len(validation_rows)},
        "training_config": {
            "seed": args.seed,
            "lre_router": {"rank": args.rank, "epochs": args.router_epochs},
            "lre_verifier": {"hidden": args.verifier_hidden, "epochs": args.verifier_epochs},
            "frugalgpt_score": {
                "architecture": "distilbert-base-uncased",
                "epochs": args.frugalgpt_epochs,
                "per_device_train_batch_size": args.frugalgpt_batch_size,
                "per_device_eval_batch_size": max(32, args.frugalgpt_batch_size * 2),
                "max_length": args.frugalgpt_max_length,
                "warmup_ratio": 0.1,
                "warmup_steps": native_metrics["config"]["warmup_steps"],
                "weight_decay": 0.01,
                "native_internal_validation_fraction": 0.2,
                "seed": 2024,
                "selection_metric": "eval_accuracy",
                "training_metrics_by_candidate": scorer_training_metrics,
                "validation_metrics_by_candidate": scorer_validation_metrics,
            },
            "frugalgpt_budget_candidates": args.budgets,
            "lre_calibration_grid": args.grid_n,
        },
        "calibration": {
            "frugalgpt": chosen_frugal,
            "lre_router_alpha": alpha_default,
            "lre_reference_quality": float(always_strong.mean_quality),
            "lre_router_validation_quality": float(chosen_router.mean_quality),
            "lre_router_quality_floor": float(args.quality_retention * always_strong.mean_quality),
            "lre_cascade_alpha": float(chosen_cascade.alpha),
            "lre_verifier_tau": float(chosen_cascade.tau),
            "lre_cascade_validation_quality": float(chosen_cascade.mean_quality),
            "lre_cascade_quality_floor": float(lre_quality_floor),
            "quality_retention": args.quality_retention,
        },
        "artifacts_sha256": hash_tree(args.artifacts_dir),
        "held_out_test_access": False,
    }
    (args.artifacts_dir / "provenance.json").write_text(
        json.dumps(provenance, indent=2), encoding="utf-8"
    )
    print(json.dumps({
        "status": "phase2_artifacts_prepared",
        "rows": provenance["rows"],
        "artifact_dir": str(args.artifacts_dir),
        "provenance_sha256": sha256_file(args.artifacts_dir / "provenance.json"),
        "held_out_test_access": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
