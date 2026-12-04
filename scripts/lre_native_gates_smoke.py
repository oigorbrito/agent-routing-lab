#!/usr/bin/env python3
"""Exercise the trained LRE router and verifier with the pinned native runtime.

Uses only synthetic text inputs and local inference. It never reads held-out
benchmark rows and never calls a model provider.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path
import subprocess
import sys
import zipfile

from sentence_transformers import SentenceTransformer

# This script lives under scripts/, which also contains a legacy harness.py
# module. Put the repository root first so `import harness` resolves the
# actual harness package rather than the similarly named script module.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from adapter_lab.contract import EvaluationRequest
from adapters.llm_routing_engine import LLMRoutingEngineAdapter
from cascade import CascadeEngine, LLMRoutingEngineStrategy, RunRequest
from cascade.testing import FakeModel
from harness import HarnessRuntime, LREBindings, ModelBinding
from benchmark.phase2_artifacts import validate_phase2_artifacts
from benchmark.phase2_inputs import EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION
from scripts.provision_phase2_embedding import provision_embedding


EXPECTED_LRE_COMMIT = "0e1bf796e1d9599d33776d5ae5d9f91931df5c88"
EXPECTED_WEAK = "mistralai/mistral-7b-chat"
EXPECTED_STRONG = "gpt-4-1106-preview"


def main() -> int:
    package = Path(os.environ["PHASE2_PACKAGE"]).resolve()
    output = Path(os.environ["RUNNER_TEMP"]).resolve() / "phase2-lre-runtime"
    embedding_dir = output / "embedding"
    output.mkdir(parents=True, exist_ok=True)

    summary = validate_phase2_artifacts(package)
    if summary.get("status") != "valid" or summary.get("artifact_hashes_verified") is not True:
        raise SystemExit("Phase 2 artifact package failed hash validation")
    provenance = json.loads((package / "provenance.json").read_text())
    if provenance.get("held_out_test_access") is not False:
        raise SystemExit("Phase 2 provenance does not prove held-out isolation")
    embedding_manifest = provision_embedding(package, embedding_dir)
    if (embedding_manifest["repo_id"], embedding_manifest["revision"]) != (
        EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION
    ):
        raise SystemExit("provisioned embedding snapshot differs from the frozen revision")
    if embedding_manifest.get("held_out_test_access") is not False:
        raise SystemExit("embedding provisioner did not preserve held-out isolation")

    upstream = Path("upstream/llm-routing-engine").resolve()
    revision = subprocess.run(
        ["git", "-C", str(upstream), "rev-parse", "HEAD"],
        check=True, capture_output=True, text=True,
    ).stdout.strip()
    if revision != EXPECTED_LRE_COMMIT:
        raise SystemExit(f"wrong LRE revision: expected {EXPECTED_LRE_COMMIT}, got {revision}")

    router_dir = package / "lre-router"
    verifier_dir = package / "lre-verifier"
    for directory in (router_dir, verifier_dir):
        if not (directory / "config.json").is_file() or not (directory / "weights.npz").is_file():
            raise SystemExit(f"incomplete native LRE artifact directory: {directory}")
    router_config = json.loads((router_dir / "config.json").read_text())
    verifier_config = json.loads((verifier_dir / "config.json").read_text())
    if router_config.get("embed_model_id") != EXPECTED_EMBED_MODEL_ID:
        raise SystemExit("router artifact embedding model ID mismatch")
    if router_config.get("embed_model_revision") != EXPECTED_EMBED_REVISION:
        raise SystemExit("router artifact embedding revision mismatch")
    if verifier_config.get("embed_model_revision") != EXPECTED_EMBED_REVISION:
        raise SystemExit("verifier artifact embedding revision mismatch")
    if (router_config.get("weak_model"), router_config.get("strong_model")) != (
        EXPECTED_WEAK, EXPECTED_STRONG
    ):
        raise SystemExit("router model pair differs from the frozen Phase 2 pair")
    if (verifier_config.get("weak_model"), verifier_config.get("strong_model")) != (
        EXPECTED_WEAK, EXPECTED_STRONG
    ):
        raise SystemExit("verifier model pair differs from the frozen Phase 2 pair")

    encoder = SentenceTransformer(str(embedding_dir), device="cpu", local_files_only=True)
    adapter = LLMRoutingEngineAdapter()
    prompts = [
        "Explain the difference between a compiler and an interpreter.",
        "What are practical ways to reduce memory use in a Python service?",
        "Summarize the causes of the French Revolution.",
        "How does a binary search tree maintain its ordering invariant?",
        "Give a concise explanation of photosynthesis.",
        "What is the difference between TCP and UDP?",
        "Describe a safe process for migrating a relational database.",
        "Why do seasons occur on Earth?",
        "Explain gradient descent to a beginner.",
        "What tradeoffs matter when designing a distributed cache?",
        "How can a team improve reliability of a production API?",
        "Describe the water cycle.",
    ]
    answers = [
        "A compiler translates source code before execution; an interpreter executes instructions through a runtime.",
        "Profile allocations, stream large data, bound caches, and release unused objects.",
        "The revolution arose from fiscal crisis, social inequality, Enlightenment ideas, and political conflict.",
        "Each node stores smaller keys on the left and larger keys on the right.",
    ]
    route_result = None
    cascade_result = None
    cascade_prompt = None
    cascade_answer = None
    for index, prompt in enumerate(prompts):
        query_vector = encoder.encode(prompt, normalize_embeddings=True).tolist()
        answer_text = answers[index % len(answers)]
        answer_vector = encoder.encode(answer_text, normalize_embeddings=True).tolist()
        request = EvaluationRequest(
            input={"query_embedding": query_vector, "answer_embedding": answer_vector},
            options={
                "operation": "cascade",
                "router_artifact_dir": str(router_dir),
                "verifier_artifact_dir": str(verifier_dir),
                "weak_model": EXPECTED_WEAK,
                "strong_model": EXPECTED_STRONG,
            },
            request_id=f"phase2-lre-smoke-{index}",
        )
        result = adapter.evaluate(request)
        if result.output.get("selected_model") not in (EXPECTED_WEAK, EXPECTED_STRONG):
            raise SystemExit(f"native LRE selected an unknown model: {result.output}")
        probability = float(result.output["router_probability"])
        if not math.isfinite(probability) or not 0.0 <= probability <= 1.0:
            raise SystemExit(f"native router returned invalid probability: {probability}")
        if route_result is None:
            route_request = EvaluationRequest(
                input={"query_embedding": query_vector},
                options={
                    "operation": "route",
                    "router_artifact_dir": str(router_dir),
                    "weak_model": EXPECTED_WEAK,
                    "strong_model": EXPECTED_STRONG,
                },
                request_id="phase2-lre-route-smoke",
            )
            route = adapter.evaluate(route_request)
            if route.output.get("tier") not in ("weak", "strong"):
                raise SystemExit(f"native route operation returned invalid tier: {route.output}")
            route_result = dict(route.output)
        if result.metadata.get("native_verifier_operation") == "routing.verifier.VerifierParams.score":
            score = float(result.output["verifier_score"])
            tau = float(result.output["verifier_tau"])
            if not (math.isfinite(score) and 0.0 <= score <= 1.0 and math.isfinite(tau)):
                raise SystemExit("native verifier returned invalid score or threshold")
            cascade_result = dict(result.output)
            cascade_prompt = prompt
            cascade_answer = answer_text
            break

    if route_result is None:
        raise SystemExit("native LRE router operation was not exercised")
    if cascade_result is None:
        raise SystemExit("no synthetic prompt entered the weak-tier verifier path")

    # Compose the real trained LRE adapter with the repository's generic
    # CascadeEngine. FakeModel provides deterministic outputs/costs, so this
    # executes route -> weak generation -> verifier -> optional strong
    # escalation without any provider API calls.
    weak_fixture = FakeModel(
        EXPECTED_WEAK,
        [cascade_answer],
        estimated_cost=0.001,
    )
    strong_fixture = FakeModel(
        EXPECTED_STRONG,
        ["Deterministic offline strong-tier response."],
        estimated_cost=0.002,
    )
    strategy = LLMRoutingEngineStrategy(
        adapter,
        query_embedding=encoder.encode(
            cascade_prompt, normalize_embeddings=True
        ).tolist(),
        answer_embedder=lambda answer: encoder.encode(
            answer, normalize_embeddings=True
        ).tolist(),
        router_artifact_dir=str(router_dir),
        verifier_artifact_dir=str(verifier_dir),
        weak_model=EXPECTED_WEAK,
        strong_model=EXPECTED_STRONG,
    )
    engine = CascadeEngine(
        {
            EXPECTED_WEAK: weak_fixture,
            EXPECTED_STRONG: strong_fixture,
        },
        strategy,
    )
    engine_result = engine.run(RunRequest(
        task=cascade_prompt,
        weak_model_id=EXPECTED_WEAK,
        strong_model_id=EXPECTED_STRONG,
        max_calls=2,
        max_depth=2,
        max_cost=0.01,
        request_id="phase2-lre-composed-engine-smoke",
    ))
    engine_call_ids = [call.model_id for call in engine_result.calls]
    if engine_result.status != "completed" or not engine_result.final_answer:
        raise SystemExit(
            f"composed CascadeEngine did not complete: "
            f"status={engine_result.status}, reason={engine_result.reason}"
        )
    if not engine_call_ids or engine_call_ids[0] != EXPECTED_WEAK:
        raise SystemExit(f"composed engine did not start with the trained weak tier: {engine_call_ids}")
    if engine_call_ids not in (
        [EXPECTED_WEAK],
        [EXPECTED_WEAK, EXPECTED_STRONG],
    ):
        raise SystemExit(f"composed engine used an invalid model sequence: {engine_call_ids}")

    # Exercise the public HarnessRuntime entry point as well, not only
    # CascadeEngine directly. This is the same injection surface a deployment
    # factory uses, with local deterministic model callables.
    harness_weak = FakeModel(
        EXPECTED_WEAK, [cascade_answer], estimated_cost=0.001,
    )
    harness_strong = FakeModel(
        EXPECTED_STRONG, ["Deterministic offline harness strong-tier response."],
        estimated_cost=0.002,
    )
    runtime = HarnessRuntime(
        models={
            EXPECTED_WEAK: ModelBinding(
                EXPECTED_WEAK, harness_weak.generate, estimated_cost=0.001,
            ),
            EXPECTED_STRONG: ModelBinding(
                EXPECTED_STRONG, harness_strong.generate, estimated_cost=0.002,
            ),
        },
        lre=LREBindings(
            query_embedding=tuple(encoder.encode(
                cascade_prompt, normalize_embeddings=True
            ).tolist()),
            answer_embedder=lambda answer: encoder.encode(
                answer, normalize_embeddings=True
            ).tolist(),
            router_artifact_dir=str(router_dir),
            verifier_artifact_dir=str(verifier_dir),
            weak_model_id=EXPECTED_WEAK,
            strong_model_id=EXPECTED_STRONG,
        ),
        execution_path="lre",
    )
    try:
        harness_result = runtime.run(RunRequest(
            task=cascade_prompt,
            weak_model_id=EXPECTED_WEAK,
            strong_model_id=EXPECTED_STRONG,
            max_calls=2,
            max_depth=2,
            max_cost=0.01,
            request_id="phase2-lre-harness-runtime-smoke",
        ))
    finally:
        runtime.close()
    harness_call_ids = [call["model_id"] for call in harness_result.model_calls]
    if harness_result.status != "completed" or not harness_result.final_answer:
        raise SystemExit(
            f"HarnessRuntime did not complete: status={harness_result.status}, "
            f"reason={harness_result.reason}"
        )
    if harness_result.execution_path != "lre" or not harness_call_ids:
        raise SystemExit("HarnessRuntime did not execute the configured LRE path")
    if harness_call_ids[0] != EXPECTED_WEAK or harness_call_ids not in (
        [EXPECTED_WEAK], [EXPECTED_WEAK, EXPECTED_STRONG]
    ):
        raise SystemExit(f"HarnessRuntime used an invalid model sequence: {harness_call_ids}")

    evidence = {
        "status": "passed",
        "upstream_commit": revision,
        "upstream_operations": [
            "gateway.router.RouterGate.load -> RouterGate.decide",
            "routing.verifier.VerifierParams.load -> VerifierParams.score",
        ],
        "router": route_result,
        "cascade": cascade_result,
        "cascade_prompt": cascade_prompt,
        "composed_engine": {
            "status": engine_result.status,
            "calls": engine_call_ids,
            "final_answer": engine_result.final_answer,
            "synthetic_total_cost": engine_result.total_cost,
            "terminal_reason": engine_result.reason,
            "composition": "CascadeEngine -> LLMRoutingEngineStrategy -> native trained LRE router/verifier",
        },
        "harness_runtime": {
            "status": harness_result.status,
            "execution_path": harness_result.execution_path,
            "calls": harness_call_ids,
            "final_answer": harness_result.final_answer,
            "total_cost": harness_result.total_cost,
            "trace_scope": harness_result.trace_scope,
        },
        "model_pair": [EXPECTED_WEAK, EXPECTED_STRONG],
        "embedding": {
            "model_id": embedding_manifest["repo_id"],
            "revision": embedding_manifest["revision"],
            "tree_sha256": embedding_manifest["tree_sha256"],
            "files": len(embedding_manifest["files"]),
        },
        "router_alpha_default": router_config["alpha_default"],
        "cascade_alpha_default": verifier_config["alpha_cascade_default"],
        "verifier_tau_default": verifier_config["tau_default"],
        "held_out_test_access": False,
        "provider_calls": False,
        "inference_inputs": "synthetic text only",
    }
    evidence_path = output / "lre-smoke-result.json"
    evidence_path.write_text(json.dumps(evidence, indent=2) + "\n")
    print(json.dumps(evidence, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
