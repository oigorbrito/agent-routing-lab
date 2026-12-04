#!/usr/bin/env python3
"""Opt-in smoke test for a provisioned, native FrugalGPT cascade artifact.

No artifact is downloaded and no provider API is called. The supplied JSON
fixture provides deterministic responses and explicitly synthetic costs.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import types


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-src", type=Path, required=True,
                        help="Pinned FrugalGPT checkout's src directory")
    parser.add_argument("--artifact-dir", type=Path, required=True,
                        help="Directory containing cascade_strategy.json and scorer subdirectories")
    parser.add_argument("--providers-json", type=Path, required=True,
                        help="JSON map: service name -> {answer: str, cost: number}")
    parser.add_argument("--query", required=True)
    parser.add_argument("--budget", type=float, required=True,
                        help="Exact budget key present in cascade_strategy.json")
    parser.add_argument("--tokenizer-dir", type=Path,
                        help="Optional local, revision-pinned DistilBERT tokenizer snapshot")
    parser.add_argument("--score-max-length", type=int, default=128,
                        help="Validated scorer truncation length")
    return parser.parse_args()


def validate_artifact_layout(artifact_dir: Path, strategy: dict, budget: float) -> list[str]:
    """Fail fast unless the directory matches the native LLMCascade.load contract."""
    budgets = strategy.get("budget", {})
    available = sorted(budgets.keys())
    matching_keys = []
    for key in available:
        try:
            if math.isclose(float(key), budget, rel_tol=0.0, abs_tol=1e-12):
                matching_keys.append(key)
        except (TypeError, ValueError):
            continue
    if len(matching_keys) != 1:
        raise SystemExit(
            f"budget {budget!r} must match exactly one native strategy key; "
            f"matches={matching_keys}, available={available}"
        )
    budget_key = matching_keys[0]
    budget_data = budgets[budget_key]
    if not isinstance(budget_data, dict):
        raise SystemExit(f"native strategy budget entry {budget_key!r} is not an object")
    model_ids = budget_data.get("model_list")
    thresholds = budget_data.get("thres_list")
    if (not isinstance(model_ids, list) or not model_ids
            or any(not isinstance(name, str) or not name for name in model_ids)
            or len(set(model_ids)) != len(model_ids)):
        raise SystemExit("native strategy model_list must contain unique non-empty service IDs")
    for service_id in model_ids:
        service_path = Path(service_id)
        if service_path.is_absolute() or any(part in {"", ".", ".."} for part in service_id.split("/")) or "\\" in service_id:
            raise SystemExit(f"unsafe scorer service ID path: {service_id!r}")
    if (not isinstance(thresholds, list) or len(thresholds) != len(model_ids)
            or any(isinstance(value, bool) or not isinstance(value, (int, float))
                   or not math.isfinite(float(value)) for value in thresholds)):
        raise SystemExit("native strategy thres_list must contain one finite numeric threshold per model")

    # Upstream loadmodelnames() treats every leaf directory as a scorer.
    leaf_dirs = []
    for root, dirs, _files in os.walk(artifact_dir):
        if not dirs and Path(root) != artifact_dir:
            leaf_dirs.append(Path(root))
    actual_ids = {path.relative_to(artifact_dir).as_posix() for path in leaf_dirs}
    expected_ids = set(model_ids)
    missing_ids = expected_ids - actual_ids
    if missing_ids:
        raise SystemExit(
            "native strategy references scorer directories absent from the artifact; "
            f"missing={sorted(missing_ids)}"
        )

    # Upstream LLMCascade.load() loads every leaf directory, including scorers
    # not selected by the budget's active model chain. Validate all of them.
    for service_id in sorted(actual_ids):
        scorer_dir = artifact_dir / service_id
        config_path = scorer_dir / "config.json"
        if not config_path.is_file():
            raise SystemExit(f"scorer config.json missing for {service_id!r}")
        try:
            config = json.loads(config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise SystemExit(f"invalid scorer config for {service_id!r}: {exc}") from exc
        if not any((scorer_dir / name).is_file()
                   for name in ("model.safetensors", "pytorch_model.bin")):
            raise SystemExit(f"scorer weights missing for {service_id!r}")

        # The upstream loader loads every leaf scorer, even if the active
        # budget's chain never calls it. Only active-chain scorers are passed
        # to get_score(), whose native implementation reads probability [1].
        if service_id in expected_ids:
            if config.get("model_type") != "distilbert":
                raise SystemExit(
                    f"active scorer {service_id!r} has model_type={config.get('model_type')!r}; "
                    "pinned upstream Score() defaults to a DistilBERT tokenizer"
                )
            # Validate the instantiated classifier head after from_pretrained();
            # config.json may omit num_labels while Transformers infers it.
    return list(model_ids)


def validate_active_scorer_heads(active_model_ids: list[str], loaded_scores: dict) -> None:
    """Validate the binary classifier heads actually instantiated by Transformers."""
    for service_id in active_model_ids:
        score = loaded_scores.get(service_id)
        if score is None or not callable(getattr(score, "get_model", None)):
            raise SystemExit(f"active scorer {service_id!r} was not loaded by native LLMCascade")
        scorer_model = score.get_model()
        num_labels = getattr(getattr(scorer_model, "config", None), "num_labels", None)
        if num_labels != 2:
            raise SystemExit(
                f"active scorer {service_id!r} requires num_labels=2; "
                f"loaded num_labels={num_labels!r}; native get_score() reads probability index 1"
            )


def main() -> int:
    args = parse_args()
    upstream_src = args.upstream_src.resolve()
    artifact_dir = args.artifact_dir.resolve()
    providers_path = args.providers_json.resolve()
    strategy_file = artifact_dir / "cascade_strategy.json"
    if not upstream_src.is_dir():
        raise SystemExit(f"upstream source directory not found: {upstream_src}")
    if not strategy_file.is_file():
        raise SystemExit(f"native strategy file not found: {strategy_file}")
    if not providers_path.is_file():
        raise SystemExit(f"provider fixture not found: {providers_path}")

    # Never label arbitrary source as the pinned upstream revision.
    upstream_repo = upstream_src.parent
    revision = subprocess.run(
        ["git", "-C", str(upstream_repo), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    expected_revision = "2b23e6acbd4b39f71912816640dcc59e45aa4b5e"
    if revision != expected_revision:
        raise SystemExit(
            f"wrong FrugalGPT source revision: expected {expected_revision}, got {revision}"
        )

    strategy = json.loads(strategy_file.read_text(encoding="utf-8"))
    # Match upstream loadmodelnames() semantics before importing ML dependencies.
    expected_model_ids = validate_artifact_layout(artifact_dir, strategy, args.budget)

    sys.path.insert(0, str(upstream_src))
    # Avoid FrugalGPT/__init__.py and llmvanilla.py import-time side effects.
    # LLMCascade.__init__ is intentionally bypassed below; its LLMVanilla
    # attribute is therefore not needed. Native llmcascade.py/scoring.py,
    # LLMChain, Score, artifact loading, and inference remain unmodified.
    package = types.ModuleType("FrugalGPT")
    package.__path__ = [str(upstream_src / "FrugalGPT")]
    package.__package__ = "FrugalGPT"
    sys.modules["FrugalGPT"] = package
    legacy_engine = types.ModuleType("FrugalGPT.llmvanilla")
    legacy_engine.LLMVanilla = object
    sys.modules["FrugalGPT.llmvanilla"] = legacy_engine

    # Importing service.modelservice executes provider-specific module-level
    # setup (API-key reads, SDK imports, and a GPT-2 tokenizer download).
    # The injected provider bridge does not consume GenerationParameter, so
    # provide only its inert data-carrier surface; scorer/cascade code stays native.
    service_model = types.ModuleType("service.modelservice")

    class GenerationParameter:
        def __init__(self, max_tokens=50, temperature=0.1, stop=None):
            self.max_tokens = max_tokens
            self.temperature = temperature
            self.stop = ["\\n"] if stop is None else stop

    service_model.GenerationParameter = GenerationParameter
    sys.modules["service.modelservice"] = service_model

    from FrugalGPT.llmcascade import LLMCascade
    import FrugalGPT.llmcascade as llmcascade_module
    from transformers import DistilBertTokenizerFast

    if args.score_max_length < 1 or args.score_max_length > 512:
        raise SystemExit("--score-max-length must be between 1 and 512")
    if args.tokenizer_dir is not None:
        tokenizer_dir = args.tokenizer_dir.resolve()
        if not tokenizer_dir.is_dir() or not all(
            (tokenizer_dir / name).is_file()
            for name in ("tokenizer.json", "tokenizer_config.json", "vocab.txt")
        ):
            raise SystemExit(f"pinned tokenizer snapshot is incomplete: {tokenizer_dir}")
        NativeScore = llmcascade_module.Score

        class PinnedScore(NativeScore):
            """Native Score implementation with only its tokenizer source injected."""
            def __init__(self, score_type="DistilBert", test_size=0.55):
                if score_type != "DistilBert":
                    raise SystemExit(f"unsupported Phase 2 scorer type: {score_type!r}")
                self.tokenizer = DistilBertTokenizerFast.from_pretrained(
                    str(tokenizer_dir), local_files_only=True
                )
                self.score_type = score_type
                self.test_size = test_size

        llmcascade_module.Score = PinnedScore

    from adapter_lab.contract import EvaluationRequest
    from adapters.frugalgpt.llmcascade import FrugalGPTLLMCascadeAdapter

    fixture = json.loads(providers_path.read_text(encoding="utf-8"))
    if not isinstance(fixture, dict) or not fixture:
        raise SystemExit("providers JSON must be a non-empty object")

    # Bypass only LLMCascade.__init__'s legacy LLMVanilla/provider+SQLite setup.
    # The native load(), LLMChain, Score objects, and get_completion() remain
    # the actual pinned upstream implementation. The adapter injects providers.
    native = LLMCascade.__new__(LLMCascade)
    native.MyScores = {}
    try:
        native.load(loadpath=str(artifact_dir) + os.sep, budget=args.budget)
    finally:
        if args.tokenizer_dir is not None:
            llmcascade_module.Score = NativeScore
    for loaded_score in native.MyScores.values():
        loaded_score.tokenizer.model_max_length = args.score_max_length
    native.prefix = ""
    native.score_noise_injection = False

    validate_active_scorer_heads(expected_model_ids, native.MyScores)

    model_ids = list(native.LLMChain.model_ids)
    if model_ids != expected_model_ids:
        raise SystemExit(f"native loaded model chain drifted from preflight: {model_ids}")
    missing = [model_id for model_id in model_ids if model_id not in fixture]
    if missing:
        raise SystemExit(f"provider fixture is missing strategy services: {missing}")

    calls: list[dict[str, object]] = []

    def make_provider(service_name: str):
        item = fixture[service_name]
        if not isinstance(item, dict) or not isinstance(item.get("answer"), str):
            raise SystemExit(f"invalid provider fixture for {service_name!r}")
        cost = item.get("cost")
        if isinstance(cost, bool) or not isinstance(cost, (int, float)) or cost < 0:
            raise SystemExit(f"provider fixture cost must be non-negative for {service_name!r}")

        def provider(query: str, _genparams: object) -> tuple[str, float]:
            calls.append({"service": service_name, "query": query, "fixture_cost": float(cost)})
            return item["answer"], float(cost)

        return provider

    providers = {name: make_provider(name) for name in model_ids}
    adapter = FrugalGPTLLMCascadeAdapter(
        native,
        providers,
        GenerationParameter(max_tokens=50, temperature=0.1, stop=["\\n"]),
    )
    result = adapter.evaluate(EvaluationRequest(input={"query": args.query}))

    if not calls:
        raise SystemExit("native cascade completed without invoking an injected provider")
    if not isinstance(result.output.get("answer"), str):
        raise SystemExit("native cascade returned a non-string answer")

    print(json.dumps({
        "status": "passed",
        "upstream_operation": "LLMCascade.load -> LLMCascade.get_completion",
        "model_chain": model_ids,
        "provider_calls": calls,
        "answer": result.output["answer"],
        "reported_cost": result.output["cost"],
        "cost_semantics": "synthetic fixture values; not provider billing",
        "upstream_commit": revision,
        "tokenizer_dir": str(args.tokenizer_dir.resolve()) if args.tokenizer_dir else "upstream-default",
        "score_max_length": args.score_max_length,
        "artifact_dir": str(artifact_dir),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
