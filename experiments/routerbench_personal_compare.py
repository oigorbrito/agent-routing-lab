#!/usr/bin/env python3
"""Personal local RouterBench comparison: FrugalGPT chain vs LRE cascade.

Opt-in and excluded from CI. Requires the pinned upstream checkouts, their
dependencies, and the exact RouterBench 0-shot pickle in --data-dir.

Decision inputs are predicted scores from train-only scorers. Validation
outcomes calibrate thresholds; test outcomes are reserved for reporting.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
FRUGAL_COMMIT = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
LRE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"
ROUTERBENCH_SHA256 = "ba4f77f19517610a707c374e99322d7750c30fc4ae7ff5527888595a1e65d36d"


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def hash_tree(directory: Path) -> dict[str, str]:
    return {
        str(path.relative_to(directory)): sha256(path)
        for path in sorted(directory.rglob("*")) if path.is_file()
    }


def verify_commit(repository: Path, expected: str) -> None:
    actual = subprocess.check_output(
        ["git", "-C", str(repository), "rev-parse", "HEAD"], text=True
    ).strip()
    if actual != expected:
        raise RuntimeError(
            f"Upstream checkout mismatch at {repository}: expected {expected}, got {actual}"
        )


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, required=True,
                   help="directory containing routerbench_0shot.pkl")
    p.add_argument("--frugalgpt-src", type=Path, required=True,
                   help="FrugalGPT checkout source directory")
    p.add_argument("--lre-root", type=Path, required=True,
                   help="LLM Routing Engine checkout root")
    p.add_argument("--run-dir", type=Path, default=ROOT / "runs" / "routerbench-personal")
    p.add_argument("--weak", default="mistral-7b")
    p.add_argument("--strong", default="gpt-4")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--test-frac", type=float, default=0.2)
    p.add_argument("--val-frac", type=float, default=0.1)
    p.add_argument("--quality-retention", type=float, default=0.95)
    p.add_argument("--budgets", type=int, default=21)
    p.add_argument("--router-epochs", type=int, default=60)
    p.add_argument("--verifier-epochs", type=int, default=40)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    args.data_dir = args.data_dir.resolve()
    args.run_dir = args.run_dir.resolve()
    data_path = args.data_dir / "routerbench_0shot.pkl"
    if not data_path.is_file():
        raise SystemExit(f"Dataset not found: {data_path}")
    dataset_hash = sha256(data_path)
    if dataset_hash != ROUTERBENCH_SHA256:
        raise SystemExit(
            f"Dataset SHA-256 mismatch: expected {ROUTERBENCH_SHA256}, got {dataset_hash}"
        )

    frugal_src = args.frugalgpt_src.resolve()
    lre_root = args.lre_root.resolve()
    if not (frugal_src / "FrugalGPT" / "scoring.py").is_file():
        raise SystemExit(f"FrugalGPT source not found under {frugal_src}")
    if not (lre_root / "scripts" / "train_router.py").is_file():
        raise SystemExit(f"LLM Routing Engine source not found under {lre_root}")
    verify_commit(frugal_src.parent, FRUGAL_COMMIT)
    verify_commit(lre_root, LRE_COMMIT)

    # Fail before expensive upstream training if model hints or dataset schema
    # are invalid. The upstream selector otherwise silently falls back to a
    # different pair when a hint does not match.
    sys.path.insert(0, str(lre_root))
    from routing.data import build_dataset, discover_schema
    from gateway.backends import _unwrap_response
    preflight_frame = pd.read_pickle(data_path)
    preflight_models = discover_schema(preflight_frame)
    def resolve_preflight(hint: str) -> str:
        hits = sorted(name for name in preflight_models if hint.lower() in name.lower())
        if not hits:
            raise SystemExit(
                f"Model hint {hint!r} matched no model; available={sorted(preflight_models)}"
            )
        if len(hits) > 1:
            print(f"[pair] ambiguous hint {hint!r} matched {hits}; selecting {hits[0]}")
        return hits[0]
    args.weak = resolve_preflight(args.weak)
    args.strong = resolve_preflight(args.strong)
    if args.weak == args.strong:
        raise SystemExit("weak and strong model resolved to the same model")
    preflight_ds = build_dataset(preflight_frame, preflight_models, args.weak, args.strong)
    if preflight_ds.n == 0:
        raise SystemExit("No rows have complete outcomes for the selected model pair")
    for model in (args.weak, args.strong):
        response_column = f"{model}|model_response"
        if response_column not in preflight_frame.columns:
            raise SystemExit(f"RouterBench schema missing response column: {response_column}")
    del preflight_ds, preflight_frame

    args.run_dir.mkdir(parents=True, exist_ok=True)
    router_dir = args.run_dir / "lre-router"
    verifier_dir = args.run_dir / "lre-verifier"

    # Run the pinned LRE trainers. Their two-stage split is reproduced below.
    common = [
        "--data-dir", str(args.data_dir),
        "--weak", args.weak, "--strong", args.strong,
        "--seed", str(args.seed), "--test-frac", str(args.test_frac),
        "--val-frac", str(args.val_frac),
        "--quality-retention", str(args.quality_retention),
    ]
    subprocess.run(
        [sys.executable, str(lre_root / "scripts" / "train_router.py"),
         *common, "--epochs", str(args.router_epochs),
         "--artifacts-dir", str(router_dir)],
        cwd=lre_root, check=True,
    )
    subprocess.run(
        [sys.executable, str(lre_root / "scripts" / "train_verifier.py"),
         *common, "--epochs", str(args.verifier_epochs),
         "--router-dir", str(router_dir),
         "--artifacts-dir", str(verifier_dir)],
        cwd=lre_root, check=True,
    )

    # Use exact pinned upstream data, split, embedding, and policy code.
    sys.path.insert(0, str(lre_root))
    sys.path.insert(0, str(frugal_src))
    sys.path.insert(0, str(ROOT))
    from routing.data import build_dataset, discover_schema, subset_dataset
    from routing.embeddings import embed_corpus, stratified_split
    from routing.learned import MFParams, load_json_config
    from routing.verifier import VerifierParams
    from routing.cascade import evaluate_cascade
    from adapters.frugalgpt.llmchain import _load_native_llmchain
    LLMChain = _load_native_llmchain()
    Score = importlib.import_module("FrugalGPT.scoring").Score
    fg_optimizer = importlib.import_module("FrugalGPT.optimizer")

    # The official RouterBench pickle is the only pickle this script accepts.
    # Never use pandas.read_pickle on arbitrary user-provided files.
    frame = pd.read_pickle(data_path)
    models = discover_schema(frame)

    def resolve(hint: str) -> str:
        hits = sorted(name for name in models if hint.lower() in name.lower())
        if not hits:
            raise ValueError(f"Model hint {hint!r} matched no model; available={sorted(models)}")
        if len(hits) > 1:
            print(f"[pair] ambiguous hint {hint!r} matched {hits}; matching LRE, selecting {hits[0]}")
        return hits[0]

    weak, strong = resolve(args.weak), resolve(args.strong)
    if weak == strong:
        raise ValueError("weak and strong model resolved to the same model")
    response_w, response_s = f"{weak}|model_response", f"{strong}|model_response"
    q_w, c_w = models[weak]
    q_s, c_s = models[strong]
    outcome_columns = [col for pair in models.values() for col in pair]
    identity_columns = [name for name in ("sample_id", "eval_name") if name in frame.columns]
    selected_columns = list(dict.fromkeys([
        "prompt", *identity_columns, *outcome_columns, response_w, response_s
    ]))
    required = ["prompt", q_w, c_w, q_s, c_s, response_w, response_s]
    missing = [col for col in required if col not in frame.columns]
    if missing:
        raise RuntimeError(f"RouterBench schema missing columns: {missing}")

    # Retain only two response columns. The complete frame contains 11 model
    # responses and can expand beyond 1 GB in memory after unpickling.
    numeric = frame[[q_w, c_w, q_s, c_s]].apply(pd.to_numeric, errors="coerce")

    def has_nonempty_text(value: Any) -> bool:
        if value is None or (np.isscalar(value) and pd.isna(value)):
            return False
        return bool(_unwrap_response(value).strip())

    # Keep the response text and numeric outcomes on the same original rows.
    # RouterBench contains rows with valid scores/costs but blank response cells;
    # those rows cannot be used by either native policy or its scorer.
    text_keep = (
        frame["prompt"].map(has_nonempty_text)
        & frame[response_w].map(has_nonempty_text)
        & frame[response_s].map(has_nonempty_text)
    )
    keep = numeric.notna().all(axis=1) & text_keep
    sub = frame.loc[keep, selected_columns].copy()
    del frame, numeric
    if sub.empty:
        raise RuntimeError("No rows have complete outcomes for the selected model pair")

    # This native builder defines the same row filter and outcomes as LRE.
    ds = build_dataset(sub, models, weak, strong)
    if ds.n != len(sub):
        raise RuntimeError("LRE dataset builder and response extraction rows disagree")
    prompts = ds.prompts
    weak_answers = [_unwrap_response(x) for x in sub[response_w].tolist()]
    strong_answers = [_unwrap_response(x) for x in sub[response_s].tolist()]
    if any(not x.strip() for x in prompts + weak_answers + strong_answers):
        raise RuntimeError("Empty prompt or response found after pair filtering")

    quality = np.column_stack([ds.weak_quality, ds.strong_quality])
    costs = np.column_stack([ds.weak_cost, ds.strong_cost])
    if not np.isfinite(quality).all() or np.any((quality < 0) | (quality > 1)):
        raise RuntimeError("Selected quality values must be finite and within [0, 1]")
    if not np.isfinite(costs).all() or np.any(costs < 0):
        raise RuntimeError("Selected costs must be finite and non-negative")

    row_ids = (sub["sample_id"].astype(str).tolist() if "sample_id" in sub
               else sub.index.astype(str).tolist())
    if len(set(row_ids)) != len(row_ids):
        raise RuntimeError("Row IDs are not unique after pair filtering")
    groups = ds.eval_names

    # Identical split algorithm and seeds to both LRE upstream training scripts.
    trainval_idx, test_idx = stratified_split(groups, test_frac=args.test_frac, seed=args.seed)
    train_rel, val_rel = stratified_split(
        groups[trainval_idx], test_frac=args.val_frac, seed=args.seed + 1
    )
    train_idx, val_idx = trainval_idx[train_rel], trainval_idx[val_rel]
    splits = {
        "train": [row_ids[i] for i in train_idx],
        "validation": [row_ids[i] for i in val_idx],
        "test": [row_ids[i] for i in test_idx],
    }
    (args.run_dir / "split-manifest.json").write_text(json.dumps({
        "seed": args.seed, "test_frac": args.test_frac,
        "val_frac_of_trainval": args.val_frac,
        "weak_model": weak, "strong_model": strong, "splits": splits,
    }, indent=2))
    del sub

    # Train FrugalGPT's native DistilBERT Score model separately for each
    # candidate. Its internal validation split is drawn from train_idx only.
    from transformers import set_seed
    import torch
    from sklearn.metrics import brier_score_loss, roc_auc_score

    def batch_predict_score(scorer: Any, model: Any, texts: list[str], batch_size: int = 16) -> np.ndarray:
        model.eval()
        values: list[float] = []
        for start in range(0, len(texts), batch_size):
            batch = texts[start:start + batch_size]
            encoded = scorer.tokenizer(
                batch, return_tensors="pt", truncation=True, padding=True, max_length=512
            )
            encoded = {key: value.to(model.device) for key, value in encoded.items()}
            with torch.no_grad():
                logits = model(**encoded).logits
                probabilities = torch.softmax(logits, dim=-1)[:, 1]
            values.extend(probabilities.detach().cpu().tolist())
        return np.asarray(values, dtype=float)

    predicted: dict[str, np.ndarray] = {}
    scorer_dirs: list[Path] = []
    for column, model, answers in (
        (0, weak, weak_answers), (1, strong, strong_answers)
    ):
        print(f"\n[frugalgpt] training native DistilBERT scorer for {model}", flush=True)
        set_seed(2024)
        train_texts = [f"{prompts[i]}\n\n{answers[i]}" for i in train_idx]
        train_labels = (quality[train_idx, column] >= 0.5).astype(int).tolist()
        scorer = Score(test_size=0.2)
        model_dir = args.run_dir / f"frugalgpt-scorer-{model.replace('/', '_')}"
        model_dir.mkdir(parents=True, exist_ok=True)
        # Upstream Score.train hard-codes relative Trainer output/log paths.
        # Isolate those paths per scorer so a run cannot dirty the repo root
        # or overwrite the other candidate's training logs/checkpoints.
        previous_cwd = Path.cwd()
        try:
            os.chdir(model_dir)
            native_model = scorer.train(train_texts, train_labels)
        finally:
            os.chdir(previous_cwd)
        native_model.eval()
        scorer.save(str(model_dir / "model"))
        scorer_dirs.append(model_dir)
        all_texts = [f"{prompts[i]}\n\n{answers[i]}" for i in range(len(prompts))]
        predicted[model] = batch_predict_score(scorer, native_model, all_texts)
        if predicted[model].shape != (len(prompts),) or not np.isfinite(predicted[model]).all():
            raise RuntimeError(f"Invalid FrugalGPT score output for {model}")
        del train_texts, train_labels, all_texts, scorer, native_model
    def native_inputs(indices: np.ndarray) -> tuple[dict[str, Any], dict[str, Any]]:
        responses = {
            weak: {"answer": {row_ids[i]: weak_answers[i] for i in indices},
                   "cost": {row_ids[i]: float(costs[i, 0]) for i in indices}},
            strong: {"answer": {row_ids[i]: strong_answers[i] for i in indices},
                     "cost": {row_ids[i]: float(costs[i, 1]) for i in indices}},
        }
        scores = {
            weak: {row_ids[i]: float(predicted[weak][i]) for i in indices},
            strong: {row_ids[i]: float(predicted[strong][i]) for i in indices},
        }
        return responses, scores

    def run_frugal(indices: np.ndarray, thresholds: list[float]) -> dict[str, Any]:
        responses, score_map = native_inputs(indices)
        chain = LLMChain(metric="em", L_max=2)
        chain.model_ids = [weak, strong]
        chain.thres = list(thresholds)
        return chain.predict(responses, score_map)

    val_quality, val_costs = quality[val_idx], costs[val_idx]
    # FrugalGPT's native optimizer is called directly with RouterBench reward,
    # cumulative costs and scorer-derived distances. Its task-specific train()
    # helper is intentionally bypassed because it expects QA gold JSON files.
    reward_mat = val_quality.copy()
    cumulative_cost = np.column_stack([val_costs[:, 0], val_costs.sum(axis=1)])
    distance_mat = np.column_stack([
        1.0 - predicted[weak][val_idx], 1.0 - predicted[strong][val_idx]
    ])
    weak_mean_cost = float(val_costs[:, 0].mean())
    full_chain_mean_cost = float(val_costs.sum(axis=1).mean())
    if full_chain_mean_cost <= weak_mean_cost:
        raise RuntimeError("Strong model adds no positive mean cost; calibration is degenerate")

    calibration: list[dict[str, Any]] = []
    budgets = np.linspace(weak_mean_cost, full_chain_mean_cost, max(2, args.budgets))
    for budget in budgets:
        objective, thresholds, _ = fg_optimizer.optimize(
            reward_mat, cumulative_cost, distance_mat, budget=float(budget)
        )
        if len(thresholds) != 2:
            continue
        result = run_frugal(val_idx, list(map(float, thresholds)))
        apis = result["query_apis"]
        selected = [apis[row_ids[i]][-1] for i in val_idx]
        selected_quality = [
            float(quality[i, 0] if model == weak else quality[i, 1])
            for i, model in zip(val_idx, selected)
        ]
        actual_cost = [float(result["cost"][row_ids[i]]) for i in val_idx]
        escalations = sum(len(apis[row_ids[i]]) > 1 for i in val_idx)
        calibration.append({
            "budget": float(budget), "optimizer_objective": float(objective),
            "thresholds": list(map(float, thresholds)),
            "mean_quality": float(np.mean(selected_quality)),
            "mean_cost": float(np.mean(actual_cost)),
            "strong_fraction": float(np.mean(np.asarray(selected) == strong)),
            "escalation_fraction": float(escalations / len(val_idx)),
        })
    if not calibration:
        raise RuntimeError("FrugalGPT native optimizer returned no feasible validation policy")
    target_quality = args.quality_retention * float(val_quality[:, 1].mean())
    eligible = [x for x in calibration if x["mean_quality"] >= target_quality]
    chosen_val = min(eligible, key=lambda x: x["mean_cost"]) if eligible else max(
        calibration, key=lambda x: x["mean_quality"]
    )
    frugal_test = run_frugal(test_idx, chosen_val["thresholds"])

    def frugal_metrics(result: dict[str, Any], indices: np.ndarray) -> dict[str, float]:
        apis = result["query_apis"]
        selected = [apis[row_ids[i]][-1] for i in indices]
        q = [quality[i, 0] if model == weak else quality[i, 1]
             for i, model in zip(indices, selected)]
        paid = [result["cost"][row_ids[i]] for i in indices]
        escalated = sum(len(apis[row_ids[i]]) > 1 for i in indices)
        return {
            "mean_quality": float(np.mean(q)), "mean_cost": float(np.mean(paid)),
            "strong_fraction": float(np.mean(np.asarray(selected) == strong)),
            "escalation_fraction": float(escalated / len(indices)),
        }

    # Execute LRE's pinned native artifacts on the exact same held-out IDs.
    router_params = MFParams.load(router_dir)
    router_config = load_json_config(router_dir)
    verifier_params = VerifierParams.load(verifier_dir)
    verifier_config = json.loads((verifier_dir / "config.json").read_text())
    if router_params.embed_model != verifier_params.embed_model:
        raise RuntimeError("LRE router and verifier artifacts use different embedding models")
    expected_pair = (weak, strong)
    for artifact_name, config in (("router", router_config), ("verifier", verifier_config)):
        actual_pair = (config.get("weak_model"), config.get("strong_model"))
        if actual_pair != expected_pair:
            raise RuntimeError(
                f"LRE {artifact_name} artifacts use model pair {actual_pair}, expected {expected_pair}"
            )
        expected_split = {"train": len(train_idx), "val": len(val_idx), "test": len(test_idx)}
        if config.get("split") != expected_split:
            raise RuntimeError(
                f"LRE {artifact_name} split metadata {config.get('split')} "
                f"does not match shared split {expected_split}"
            )
    v_q = embed_corpus(
        prompts, model_name=router_params.embed_model,
        cache_dir=args.data_dir, tag="prompts"
    )
    v_a = embed_corpus(
        weak_answers, model_name=verifier_params.embed_model,
        cache_dir=args.data_dir, tag="weak_answers"
    )
    alpha = float(verifier_config["alpha_cascade_default"])
    tau = float(verifier_config["tau_default"])
    test_ds = subset_dataset(ds, test_idx)
    router_probs = router_params.predict(v_q[test_idx])
    verifier_scores = verifier_params.score(v_q[test_idx], v_a[test_idx])
    lre_point = evaluate_cascade(test_ds, router_probs, verifier_scores, alpha, tau)

    test_quality, test_costs = quality[test_idx], costs[test_idx]
    scorer_diagnostics: dict[str, dict[str, float | None]] = {}
    for column, model in enumerate((weak, strong)):
        labels_test = (test_quality[:, column] >= 0.5).astype(int)
        try:
            auc = float(roc_auc_score(labels_test, predicted[model][test_idx]))
        except ValueError:
            auc = None
        scorer_diagnostics[model] = {
            "test_auc": auc,
            "test_brier": float(brier_score_loss(labels_test, predicted[model][test_idx])),
        }

    results = {
        "decision": "COMPARISON_EXECUTED",
        "dataset": {
            "file": data_path.name, "sha256": dataset_hash, "rows_after_pair_filter": len(prompts),
            "weak_model": weak, "strong_model": strong,
        },
        "upstream": {"frugalgpt_commit": FRUGAL_COMMIT, "llm_routing_engine_commit": LRE_COMMIT},
        "artifacts_sha256": {
            "frugalgpt_scorers": {
                directory.name: hash_tree(directory) for directory in scorer_dirs
            },
            "lre_router": hash_tree(router_dir),
            "lre_verifier": hash_tree(verifier_dir),
        },
        "protocol": {
            "seed": args.seed, "test_frac": args.test_frac, "val_frac_of_trainval": args.val_frac,
            "quality_retention": args.quality_retention, "acceptability_label": "quality >= 0.5",
            "frugalgpt_scorer": "native DistilBERT Score, train partition only",
            "frugalgpt_calibration": "native optimizer on validation; native LLMChain.predict",
            "lre_policy": "native router/verifier training scripts and serving artifacts",
            "test_touched_for_calibration": False,
        },
        "validation": {"frugalgpt_selected": chosen_val, "frugalgpt_budget_sweep": calibration},
        "test": {
            "frugalgpt_scorer_diagnostics": scorer_diagnostics,
            "lre_router_test_auc": float(router_config.get("test_auc", float("nan"))),
            "lre_verifier_test_auc": float(verifier_config.get("test_auc", float("nan"))),
            "frugalgpt": frugal_metrics(frugal_test, test_idx),
            "llm_routing_engine": {
                "mean_quality": float(lre_point.mean_quality),
                "mean_cost": float(lre_point.cost_per_query),
                "strong_fraction": float(lre_point.strong_fraction),
                "routed_strong_fraction": float(lre_point.routed_strong_fraction),
                "escalation_fraction": float(lre_point.escalation_rate),
                "alpha": alpha, "tau": tau,
            },
            "baselines": {
                "always_weak": {
                    "mean_quality": float(test_quality[:, 0].mean()),
                    "mean_cost": float(test_costs[:, 0].mean()),
                },
                "always_strong": {
                    "mean_quality": float(test_quality[:, 1].mean()),
                    "mean_cost": float(test_costs[:, 1].mean()),
                },
                "pair_oracle_upper_bound": {
                    "mean_quality": float(np.maximum(test_quality[:, 0], test_quality[:, 1]).mean()),
                    "mean_cost": float(np.where(
                        test_quality[:, 1] > test_quality[:, 0],
                        test_costs[:, 1], test_costs[:, 0]
                    ).mean()),
                },
                "random_50_50": {
                    "mean_quality": float(test_quality.mean()),
                    "mean_cost": float(test_costs.mean()),
                },
            },
        },
    }
    (args.run_dir / "comparison.json").write_text(json.dumps(results, indent=2))
    print("\n=== HELD-OUT TEST COMPARISON ===")
    print(json.dumps(results["test"], indent=2))
    print(f"\n[done] local artifacts: {args.run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
