"""Operator factory for an explicitly enabled, LRE-path live run.

Configuration is external and secret-free:

- ``ARL_OPERATIONAL_CONFIG`` names a JSON file stored outside the repository
  (schema ``arl-operational-config-v1``). It holds paths, the frozen model pair,
  endpoint URLs, rate cards and the task. It must not hold credentials.
- The ``ROUTING_*`` variables are read by ``deployment.provider_config``. The API
  key is read only from the variable named by ``ROUTING_API_KEY_ENV``.

Building the factory performs no provider call and no download. The Phase 2
package and the pinned embedding snapshot must already exist locally and pass
their hash checks. Run with, for example::

    PYTHONPATH=.:upstream/llm-routing-engine ARL_OPERATIONAL_CONFIG=/secure/run.json \\
      python scripts/run_harness.py --factory deployment.operational_factory:build_run

Budget note: ``ROUTING_MAX_COST_USD`` and ``ROUTING_MAX_CALLS`` are enforced by one
``GuardedProvider`` per model binding, so the combined ceiling is up to twice the
configured values.
"""
from __future__ import annotations

import json
import os
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from benchmark.phase2_artifacts import ArtifactValidationError, validate_phase2_artifacts
from benchmark.phase2_inputs import (
    EXPECTED_EMBED_MODEL_ID,
    EXPECTED_EMBED_REVISION,
    TrainingInputError,
    validate_embedding_snapshot,
)
from cascade.contracts import RunRequest
from deployment.provider_config import load_provider_config
from deployment.provider_factory import build_guarded_http_model_binding
from deployment.provider_guard import BudgetLedger
from harness import HarnessRuntime, LREBindings

CONFIG_ENV = "ARL_OPERATIONAL_CONFIG"
CONFIG_SCHEMA = "arl-operational-config-v1"
FROZEN_WEAK_MODEL = "mistralai/mistral-7b-chat"
FROZEN_STRONG_MODEL = "gpt-4-1106-preview"

_TOP_LEVEL_KEYS = {
    "schema", "phase2_package_dir", "embedding_dir", "embedding_manifest", "task", "request_id",
    "engine_max_calls", "substitution", "weak", "strong",
}
SUBSTITUTION_SCOPE = "operational-smoke-only"
_SUBSTITUTION_KEYS = {"reason", "approved_by", "authorization_reference", "scope"}
_TIER_KEYS = {"model_id", "endpoint_url", "input_price_per_million", "output_price_per_million", "max_output_tokens"}


class OperationalConfigError(ValueError):
    """Raised when the external operational configuration is missing or invalid."""


def _require_text(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise OperationalConfigError(f"{label} must be a non-empty string")
    return value.strip()


def _require_price(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < 0:
        raise OperationalConfigError(f"{label} must be a non-negative number")
    return float(value)


def load_operational_config(path: str | os.PathLike[str]) -> dict[str, Any]:
    """Parse and strictly validate the external JSON configuration."""
    config_path = Path(path)
    if not config_path.is_file():
        raise OperationalConfigError(f"operational config file does not exist: {config_path}")
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise OperationalConfigError(f"operational config is unreadable: {exc}") from exc
    if not isinstance(raw, dict):
        raise OperationalConfigError("operational config must be a JSON object")
    unknown = set(raw) - _TOP_LEVEL_KEYS
    if unknown:
        # Rejecting unknown keys keeps credentials and undeclared settings out of the file.
        raise OperationalConfigError(f"unknown configuration keys: {sorted(unknown)}")
    if raw.get("schema") != CONFIG_SCHEMA:
        raise OperationalConfigError(f"schema must be {CONFIG_SCHEMA!r}")

    config: dict[str, Any] = {
        "phase2_package_dir": _require_text(raw.get("phase2_package_dir"), "phase2_package_dir"),
        "embedding_dir": _require_text(raw.get("embedding_dir"), "embedding_dir"),
        "embedding_manifest": _require_text(raw.get("embedding_manifest"), "embedding_manifest"),
        "task": _require_text(raw.get("task"), "task"),
        "request_id": str(raw.get("request_id", "")),
    }
    tiers: dict[str, dict[str, Any]] = {}
    for tier, frozen_model in (("weak", FROZEN_WEAK_MODEL), ("strong", FROZEN_STRONG_MODEL)):
        block = raw.get(tier)
        if not isinstance(block, dict):
            raise OperationalConfigError(f"{tier} must be an object")
        unknown_tier = set(block) - _TIER_KEYS
        if unknown_tier:
            raise OperationalConfigError(f"unknown {tier} keys: {sorted(unknown_tier)}")
        model_id = _require_text(block.get("model_id"), f"{tier}.model_id")
        if model_id != frozen_model:
            # A different model is allowed only with an explicit, recorded substitution.
            # It is never selected silently.
            if raw.get("substitution") is None:
                raise OperationalConfigError(
                    f"{tier}.model_id differs from the frozen Phase 2 model {frozen_model!r}; "
                    "an explicit 'substitution' block is required"
                )
        endpoint = _require_text(block.get("endpoint_url"), f"{tier}.endpoint_url")
        max_tokens = block.get("max_output_tokens", 512)
        if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens <= 0:
            raise OperationalConfigError(f"{tier}.max_output_tokens must be a positive integer")
        tiers[tier] = {
            "model_id": model_id,
            "endpoint_url": endpoint,
            "input_price_per_million": _require_price(block.get("input_price_per_million"), f"{tier}.input_price_per_million"),
            "output_price_per_million": _require_price(block.get("output_price_per_million"), f"{tier}.output_price_per_million"),
            "max_output_tokens": max_tokens,
        }
    config["weak"] = tiers["weak"]
    config["strong"] = tiers["strong"]
    config["engine_max_calls"] = _engine_max_calls(raw.get("engine_max_calls", 2))
    config["substitution"] = _substitution(raw.get("substitution"), tiers)
    return config


def _engine_max_calls(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise OperationalConfigError("engine_max_calls must be a positive integer")
    return value


def _substitution(block: Any, tiers: Mapping[str, Mapping[str, Any]]) -> dict[str, str] | None:
    """Validate an explicit model substitution. Returns None when the frozen pair is used."""
    frozen = {"weak": FROZEN_WEAK_MODEL, "strong": FROZEN_STRONG_MODEL}
    differs = any(tiers[tier]["model_id"] != frozen[tier] for tier in frozen)
    if block is None:
        return None
    if not isinstance(block, dict):
        raise OperationalConfigError("substitution must be an object")
    if set(block) != _SUBSTITUTION_KEYS:
        raise OperationalConfigError(f"substitution keys must be exactly {sorted(_SUBSTITUTION_KEYS)}")
    if block["scope"] != SUBSTITUTION_SCOPE:
        raise OperationalConfigError(f"substitution.scope must be {SUBSTITUTION_SCOPE!r}")
    if not differs:
        raise OperationalConfigError("substitution declared but both tiers use the frozen models")
    values = {key: _require_text(block[key], f"substitution.{key}") for key in sorted(_SUBSTITUTION_KEYS)}
    for key in ("approved_by", "authorization_reference"):
        # Drafts ship with REQUIRED_ placeholders. A run must not start until the operator fills them.
        if values[key].upper().startswith(("REQUIRED", "PENDING", "TODO")):
            raise OperationalConfigError(f"substitution.{key} is a placeholder; operator authorization is required")
    return values


def _validate_package(package_dir: Path) -> None:
    summary = validate_phase2_artifacts(package_dir)
    if summary.get("status") != "valid" or summary.get("artifact_hashes_verified") is not True:
        raise ArtifactValidationError("Phase 2 package failed validation")
    provenance = json.loads((package_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance.get("held_out_test_access") is not False:
        raise ArtifactValidationError("Phase 2 provenance does not prove held-out isolation")
    pair = provenance.get("model_pair", {})
    if (pair.get("weak"), pair.get("strong")) != (FROZEN_WEAK_MODEL, FROZEN_STRONG_MODEL):
        raise ArtifactValidationError("Phase 2 package model pair differs from the frozen pair")
    for directory in ("lre-router", "lre-verifier"):
        target = package_dir / directory
        if not (target / "config.json").is_file() or not (target / "weights.npz").is_file():
            raise ArtifactValidationError(f"incomplete native LRE artifact directory: {target}")
        artifact_config = json.loads((target / "config.json").read_text(encoding="utf-8"))
        if artifact_config.get("embed_model_id") != EXPECTED_EMBED_MODEL_ID:
            raise ArtifactValidationError(f"{directory} embedding model ID mismatch")
        if artifact_config.get("embed_model_revision") != EXPECTED_EMBED_REVISION:
            raise ArtifactValidationError(f"{directory} embedding revision mismatch")
        if (artifact_config.get("weak_model"), artifact_config.get("strong_model")) != (
            FROZEN_WEAK_MODEL, FROZEN_STRONG_MODEL,
        ):
            raise ArtifactValidationError(f"{directory} model pair differs from the frozen pair")


def build_run(
    environ: Mapping[str, str] | None = None,
    *,
    encoder_factory: Callable[[Path], Any] | None = None,
) -> tuple[HarnessRuntime, RunRequest]:
    """Assemble the guarded LRE runtime and the single run request from external config.

    ``encoder_factory`` is an injection point for tests; by default the pinned
    local Sentence-Transformers snapshot is loaded with ``local_files_only=True``.
    """
    env = os.environ if environ is None else environ
    config_file = env.get(CONFIG_ENV, "").strip()
    if not config_file:
        raise OperationalConfigError(f"{CONFIG_ENV} must name the external configuration file")

    # Live-mode opt-in is checked first so that a disabled deployment fails before any I/O on artifacts.
    provider = load_provider_config(env)
    if not provider.enabled:
        raise ValueError("live provider mode is disabled")

    config = load_operational_config(config_file)
    package_dir = Path(config["phase2_package_dir"]).resolve()
    _validate_package(package_dir)

    embedding_dir = Path(config["embedding_dir"]).resolve()
    embedding_manifest = Path(config["embedding_manifest"]).resolve()
    try:
        validate_embedding_snapshot(embedding_dir, embedding_manifest)
    except TrainingInputError as exc:
        raise ArtifactValidationError(f"embedding snapshot rejected: {exc}") from exc

    if encoder_factory is None:
        from sentence_transformers import SentenceTransformer

        def encoder_factory(path: Path) -> Any:  # pragma: no cover - exercised by the real-run phase
            return SentenceTransformer(str(path), device="cpu", local_files_only=True)

    encoder = encoder_factory(embedding_dir)
    task = config["task"]
    query_embedding = tuple(encoder.encode(task, normalize_embeddings=True).tolist())

    # One ledger for the whole run: the aggregate call and cost ceiling covers both models.
    if provider.total_max_cost_usd is None or provider.total_max_calls is None:
        raise ValueError("live provider mode requires aggregate cost and call ceilings")
    ledger = BudgetLedger(
        max_cost_usd=provider.total_max_cost_usd, max_calls=provider.total_max_calls,
    )
    weak_id = config["weak"]["model_id"]
    strong_id = config["strong"]["model_id"]
    bindings = {}
    for tier in ("weak", "strong"):
        block = config[tier]
        binding, _guard = build_guarded_http_model_binding(
            provider,
            model_id=block["model_id"],
            endpoint_url=block["endpoint_url"],
            input_price_per_million=block["input_price_per_million"],
            output_price_per_million=block["output_price_per_million"],
            max_output_tokens=block["max_output_tokens"],
            ledger=ledger,
        )
        bindings[block["model_id"]] = binding

    runtime = HarnessRuntime(
        models=bindings,
        lre=LREBindings(
            query_embedding=query_embedding,
            answer_embedder=lambda answer: encoder.encode(answer, normalize_embeddings=True).tolist(),
            router_artifact_dir=str(package_dir / "lre-router"),
            verifier_artifact_dir=str(package_dir / "lre-verifier"),
            weak_model_id=weak_id,
            strong_model_id=strong_id,
        ),
        execution_path="lre",
    )
    substitution = config["substitution"]
    request = RunRequest(
        task=task,
        weak_model_id=weak_id,
        strong_model_id=strong_id,
        max_calls=config["engine_max_calls"],
        request_id=config["request_id"],
        # Recorded with the request so a substituted run can never be mistaken for the frozen pair.
        metadata={
            "model_pair_frozen": "true" if substitution is None else "false",
            "artifact_pair": f"{FROZEN_WEAK_MODEL}|{FROZEN_STRONG_MODEL}",
            **({"substitution_scope": substitution["scope"],
                "substitution_reason": substitution["reason"],
                "substitution_authorization": substitution["authorization_reference"]}
               if substitution else {}),
        },
    )
    return runtime, request
