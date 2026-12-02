#!/usr/bin/env python3
"""Opt-in smoke test for a provisioned, native FrugalGPT cascade artifact.

No artifact is downloaded and no provider API is called. The supplied JSON
fixture provides deterministic responses and explicitly synthetic costs.
"""
from __future__ import annotations

import argparse
import json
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
    return parser.parse_args()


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
    budget_key = str(args.budget)
    if budget_key not in strategy.get("budget", {}):
        available = sorted(strategy.get("budget", {}).keys())
        raise SystemExit(
            f"budget {budget_key!r} is absent from native strategy; available: {available}"
        )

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

    from FrugalGPT.llmcascade import LLMCascade
    from service.modelservice import GenerationParameter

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
    native.load(loadpath=str(artifact_dir) + os.sep, budget=args.budget)
    native.prefix = ""
    native.score_noise_injection = False

    model_ids = list(native.LLMChain.model_ids)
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
        "artifact_dir": str(artifact_dir),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
