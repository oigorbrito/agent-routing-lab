#!/usr/bin/env python3
"""Personal, local RouterBench comparison: FrugalGPT chain vs LRE cascade.

This is an opt-in experiment, not part of CI. It downloads/trains nothing
implicitly: the RouterBench pickle must already be in --data-dir, and both
pinned upstream checkouts plus their dependencies must be installed locally.

The only decision inputs are model scores predicted by train-only scorers.
Observed validation outcomes are used only for threshold calibration; test
outcomes are used only once for reporting.
"""
from __future__ import annotations

import argparse
import hashlib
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


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", type=Path, required=True,
                   help="directory containing routerbench_0shot.pkl")
    p.add_argument("--frugalgpt-src", type=Path, required=True,
                   help="FrugalGPT checkout's src directory")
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
    p.add_argument("--skip-lre-training", action="store_true",
                   help="reuse router/verifier artifacts already in run-dir")
    p.add_argument("--router-epochs", type=int, default=60)
    p.add_argument("--verifier-epochs", type=int, default=40)
    return p.parse_args()


def main() -> int:
    args = parse_args()
    data_path = args.data_dir / "routerbench_0shot.pkl"
    if not data_path.is_file():
        raise SystemExit(f"Dataset not found: {data_path}")
    frugal_src = args.frugalgpt_src.resolve()
    lre_root = args.lre_root.resolve()
    if not (frugal_src / "FrugalGPT" / "scoring.py").is_file():
        raise SystemExit(f"FrugalGPT source not found under {frugal_src}")
    if not (lre_root / "scripts" / "train_router.py").is_file():
        raise SystemExit(f"LLM Routing Engine source not found under {lre_root}")

    args.run_dir.mkdir(parents=True, exist_ok=True)
    router_dir = args.run_dir / "lre-router"
    verifier_dir = args.run_dir / "lre-verifier"

    # Train LRE using its own pinned training scripts. Both scripts implement
    # the same deterministic eval_name-stratified split used below.
    if not args.skip_lre_training:
        common = [
            "--data-dir", str(args.data_dir.resolve()),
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

    # Import the exact pinned upstream data/split/embedding implementations.
    sys.path.insert(0, str(lre_root))
    sys.path.insert(0, str(frugal_src))
    sys.path.insert(0, str(ROOT))
    from routing.data import build_dataset, discover_schema, subset_dataset
    from routing.embeddings import embed_corpus, stratified_split
    from routing.learned import MFParams, load_json_config
    from routing.verifier import VerifierParams
    from routing.cascade import evaluate_cascade
    from gateway.backends import _unwrap_response
    from FrugalGPT.scoring import Score
    from FrugalGPT import optimizer as fg_optimizer
    from adapters.frugalgpt.llmchain import _load_native_llmchain

    # RouterBench pickle is a trusted, known source for this local experiment.
    # Never load arbitrary user-supplied pickle files with pandas.read_pickle.
    frame = pd.read_pickle(data_path)
    models = discover_schema(frame)

    def resolve(hint: str) -> str:
        hits = sorted(name for name in models if hint.lower() in name.lower())
        if len(hits) != 1:
            raise ValueError(
                f"Model hint {hint!r} must resolve uniquely; matches={hits}. "
                f"Available models={sorted(models)}"
            )
        return hits[0]

    weak, strong = resolve(args.weak), resolve(args.strong)
    if weak == strong:
        raise ValueError("weak and strong model resolved to the same model")
    q_w, c_w = models[weak]
    q_s, c_s = models[strong]
    response_w, response_s = f"{weak}|model_response", f"{strong}|model_response"
    required = ["prompt", q_w, c_w, q_s, c_s, response_w, response_s]
    missing = [col for col in required if col not in frame.columns]
    if missing:
        raise RuntimeError(f"RouterBench schema missing required columns: {missing}")

    numeric = frame[[q_w, c_w, q_s, c_s]].apply(pd.to_numeric, errors="coerce")
    keep = numeric.notna().all(axis=1)
    sub = frame.loc[keep].copy()
    numeric = numeric.loc[keep]
    if sub.empty:
        raise RuntimeError("No rows have complete quality/cost outcomes for this model pair")

    prompts = sub["prompt"].astype(str).tolist()
    weak_answers = [_unwrap_response(x) for x in sub[response_w].tolist()]
    strong_answers = [_unwrap_response(x) for x in sub[response_s].tolist()]
    if any(not x.strip() for x in prompts):
        raise RuntimeError("Empty prompt found after row filtering")
    if any(not x.strip() for x in weak_answers + strong_answers):
        raise RuntimeError("Empty candidate response found after row filtering")

    quality = np.column_stack([
        pd.to_numeric(sub[q_w], errors="coerce").to_numpy(dtype=float),
        pd.to_numeric(sub[q_s], errors="coerce").to_numpy(dtype=float),
    ])
    costs = np.column_stack([
        pd.to_numeric(sub[c_w], errors="coerce").to_numpy(dtype=float),
        pd.to_numeric(sub[c_s], errors="coerce").to_numpy(dtype=float),
    ])
    if not np.isfinite(quality).all() or np.any((quality < 0) | (quality > 1)):
        raise RuntimeError("Selected model quality values must be finite and within [0, 1]")
    if not np.isfinite(costs).all() or np.any(costs < 0):
        raise RuntimeError("Selected model costs must be finite and non-negative")

    if "eval_name" in sub:
        groups = sub["eval_name"].astype(str).to_numpy()
    else:
        raise RuntimeError("eval_name is required to reproduce LRE's stratified split")
    if "sample_id" in sub:
        row_ids = sub["sample_id"].astype(str).tolist()
    else:
        row_ids = sub.index.astype(str).tolist()
    if len(set(row_ids)) != len(row_ids):
        raise RuntimeError("Stable row IDs are not unique after pair filtering")

    # Exactly the same two-stage split as both LRE upstream training scripts.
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
        "seed": args.seed, "test_frac": args.test_frac, "val_frac_of_trainval": args.val_frac,
        "weak_model": weak, "strong_model": strong, "splits": splits,
    }, indent=2))

    # Fit one native FrugalGPT Score classifier per candidate. Its internal
    # validation split is drawn only from train_idx; val/test rows never enter
    # scorer fitting. Use the same binary acceptability rule as LRE's verifier.
    from transformers import set_seed
    train_texts = {
        weak: [f"{prompts[i]}\n\n{weak_answers[i]}" for i in train_idx],
        strong: [f"{prompts[i]}\n\n{strong_answers[i]}" for i in train_idx],
    }
    all_texts = {
        weak: [f"{prompts[i]}\n\n{weak_answers[i]}" for i in range(len(prompts))],
        strong: [f"{prompts[i]}\n\n{strong_answers[i]}" for i in range(len(prompts))],
    }
    labels = {
        weak: (quality[train_idx, 0] >= 0.5).astype(int).tolist(),
        strong: (quality[train_idx, 1] >= 0.5).astype(int).tolist(),
    }
    predicted: dict[str, np.ndarray] = {}
    for model in (weak, strong):
        print(f"\n[frugalgpt] training native DistilBERT scorer for {model}", flush=True)
        set_seed(2024)
        scorer = Score(test_size=0.2)
        native_model = scorer.train(train_texts[model], labels[model])
        model_dir = args.run_dir / f"frugalgpt-scorer-{model.replace('/', '_')}"
        scorer.save(str(model_dir))
        predicted[model] = np.asarray(scorer.gen_score(native_model, all_texts[model]), dtype=float)
        if predicted[model].shape != (len(prompts),):
            raise RuntimeError(f"Unexpected score shape for {model}: {predicted[model].shape}")
        if not np.isfinite(predicted[model]).all():
            raise RuntimeError(f"Non-finite FrugalGPT scores for {model}")

    # Build FrugalGPT's native response/cache structures. The native chain
    # optimizer is used for validation calibration; native predict is used
    # for both validation and held-out test execution.
    def native_inputs(indices: np.ndarray) -> tuple[dict[str, Any], dict[str, Any]]:
        ids = [row_ids[i] for i in indices]
        responses = {
            weak: {"answer": {row_ids[i]: weak_answers[i] for i in indices},
                   "cost": {row_ids[i]: float(costs[i, 0]) for i in indices}},
            strong: {"answer": {row_ids[i]: strong_answers[i] for i in indices},
                     "cost": {row_ids[i]: float(costs[i, 1]) for i in indices}},
        }
        score_map = {
            weak: {row_ids[i]: float(predicted[weak][i]) for i in indices},
            strong: {row_ids[i]: float(predicted[strong][i]) for i in indices},
        }
        return responses, score_map

    def run_frugal(indices: np.ndarray, thresholds: list[float]) -> dict[str, Any]:
        responses, score_map = native_inputs(indices)
        chain = _load_native_llmchain()(metric="em", L_max=2)
        chain.model_ids = [weak, strong]
        chain.thres = list(thresholds)
        return chain.predict(responses, score_map)

    val_responses, val_score_map = native_inputs(val_idx)
    val_quality = quality[val_idx]
    val_costs = costs[val_idx]
    # Native optimizer expects reward/quality, cumulative cost, and distance
    # matrices. This mirrors FrugalGPT's construct_data but avoids its
    # task-specific evaluate_batch JSON schema, which RouterBench does not use.
    reward_mat = val_quality.copy()
    cumulative_cost = np.column_stack([val_costs[:, 0], val_costs.sum(axis=1)])
    distance_mat = np.column_stack([
        1.0 - predicted[weak][val_idx],
        1.0 - predicted[strong][val_idx],
    ])
    weak_mean_cost = float(val_costs[:, 0].mean())
    full_chain_mean_cost = float(val_costs.sum(axis=1).mean())
    if full_chain_mean_cost <= weak_mean_cost:
        raise RuntimeError("Strong model adds no positive mean cost; budget calibration is degenerate")

    calibration: list[dict[str, Any]] = []
    budgets = np.linspace(weak_mean_cost, full_chain_mean_cost, max(2, args.budgets))
    for budget in budgets:
        objective, thresholds, _ = fg_optimizer.optimize(
            reward_mat, cumulative_cost, distance_mat, budget=float(budget)
        )
        if not thresholds:
            continue
        result = run_frugal(val_idx, list(map(float, thresholds)))
        apis = result["query_apis"]
        chosen = [apis[row_ids[i]][-1] for i in val_idx]
        selected_quality = [
            float(quality[i, 0] if model == weak else quality[i, 1])
            for i, model in zip(val_idx, chosen)
        ]
        actual_cost = [float(result["cost"][row_ids[i]]) for i in val_idx]
        escalations = sum(len(apis[row_ids[i]]) > 1 for i in val_idx)
        calibration.append({
            "budget": float(budget), "optimizer_objective": float(objective),
            "thresholds": list(map(float, thresholds)),
            "mean_quality": float(np.mean(selected_quality)),
            "mean_cost": float(np.mean(actual_cost)),
            "strong_fraction": float(np.mean(np.asarray(chosen) == strong)),
            "escalation_fraction": float(escalations / len(val_idx)),
        })
    if not calibration:
        raise RuntimeError("FrugalGPT native optimizer returned no feasible validation policy")
    target_quality = args.quality_retention * float(val_quality[:, 1].mean())
    eligible = [x for x in calibration if x["mean_quality"] >= target_quality]
    chosen_val = min(eligible, key=lambda x: x["mean_cost"]) if eligible else max(
        calibration, key=lambda x: x["mean_quality"]
    )
    thresholds = chosen_val["thresholds"]
    frugal_test = run_frugal(test_idx, thresholds)

    def frugal_metrics(result: dict[str, Any], indices: np.ndarray) -> dict[str, float]:
        apis = result["query_apis"]
        selected = [apis[row_ids[i]][-1] for i in indices]
        q = [quality[i, 0] if model == weak else quality[i, 1]
             for i, model in zip(indices, selected)]
        costs_paid = [result["cost"][row_ids[i]] for i in indices]
        escalations = sum(len(apis[row_ids[i]]) > 1 for i in indices)
        return {
            "mean_quality": float(np.mean(q)),
            "mean_cost": float(np.mean(costs_paid)),
            "strong_fraction": float(np.mean(np.asarray(selected) == strong)),
            "escalation_fraction": float(escalations / len(indices)),
        }

    # LRE artifacts were trained on the same pinned split. Recreate the
    # identical frozen embeddings and execute its native router/verifier.
    ds = build_dataset(sub, models, weak, strong)
    if ds.n != len(prompts):
        raise RuntimeError("LRE dataset builder and shared response filter disagree")
    v_q = embed_corpus(prompts, cache_dir=args.data_dir, tag="prompts")
    v_a = embed_corpus(weak_answers, cache_dir=args.data_dir, tag="weak_answers")
    router_params = MFParams.load(router_dir)
    verifier_params = VerifierParams.load(verifier_dir)
    verifier_config = json.loads((verifier_dir / "config.json").read_text())
    alpha = float(verifier_config["alpha_cascade_default"])
    tau = float(verifier_config["tau_default"])
    test_ds = subset_dataset(ds, test_idx)
    lre_router_probs = router_params.predict(v_q[test_idx])
    lre_verifier_scores = verifier_params.score(v_q[test_idx], v_a[test_idx])
    lre_point = evaluate_cascade(test_ds, lre_router_probs, lre_verifier_scores, alpha, tau)

    test_quality = quality[test_idx]
    baselines = {
        "always_weak": {
            "mean_quality": float(test_quality[:, 0].mean()),
            "mean_cost": float(costs[test_idx, 0].mean()),
        },
        "always_strong": {
            "mean_quality": float(test_quality[:, 1].mean()),
            "mean_cost": float(costs[test_idx, 1].mean()),
        },
    }
    results = {
        "decision": "COMPARISON_EXECUTED",
        "dataset": {
            "file": data_path.name, "sha256": sha256(data_path), "rows_after_pair_filter": len(prompts),
            "weak_model": weak, "strong_model": strong,
        },
        "upstream": {"frugalgpt_commit": FRUGAL_COMMIT, "llm_routing_engine_commit": LRE_COMMIT},
        "protocol": {
            "seed": args.seed, "test_frac": args.test_frac, "val_frac_of_trainval": args.val_frac,
            "quality_retention": args.quality_retention,
            "quality_acceptability_label": "quality >= 0.5",
            "frugalgpt_scorer": "native DistilBERT Score; fit on train only; internal validation carved from train",
            "frugalgpt_calibration": "native optimizer on validation outcomes; native LLMChain.predict",
            "lre_policy": "native RouterGate/VerifierParams artifacts trained by pinned upstream scripts",
            "test_touched_for_calibration": False,
        },
        "validation": {
            "frugalgpt_selected": chosen_val,
            "frugalgpt_budget_sweep": calibration,
        },
        "test": {
            "frugalgpt": frugal_metrics(frugal_test, test_idx),
            "llm_routing_engine": {
                "mean_quality": float(lre_point.mean_quality),
                "mean_cost": float(lre_point.cost_per_query),
                "strong_fraction": float(lre_point.strong_fraction),
                "routed_strong_fraction": float(lre_point.routed_strong_fraction),
                "escalation_fraction": float(lre_point.escalation_rate),
                "alpha": alpha, "tau": tau,
            },
            "baselines": baselines,
        },
    }
    (args.run_dir / "comparison.json").write_text(json.dumps(results, indent=2))
    print("\n=== HELD-OUT TEST COMPARISON ===")
    print(json.dumps(results["test"], indent=2))
    print(f"\n[done] local artifacts: {args.run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
