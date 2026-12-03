"""Load a validated RouterBench Phase 2 artifact package into harness bindings.

The gate is benchmark.phase2_artifacts.validate_phase2_artifacts. This module
never bypasses it, never loads model weights, and never runs inference. Its only
job is to expose validated paths and calibrated values to the harness.

Calibration note: the native LRE strategy takes one ``alpha`` for both the
route decision and the joint cascade. The harness path is the joint cascade, so
the calibrated ``lre_cascade_alpha`` is the value wired in. The calibrated
``lre_router_alpha`` is recorded in the package but is not used by this path.
"""
from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from benchmark.phase2_artifacts import ArtifactValidationError, validate_phase2_artifacts
from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR
from harness.runtime import LREBindings


@dataclass(frozen=True)
class Phase2Package:
    """Validated paths and calibrated values from one Phase 2 artifact package."""
    root: Path
    rows: Mapping[str, int]
    lre_router_dir: Path
    lre_verifier_dir: Path
    lre_router_alpha: float
    lre_cascade_alpha: float
    lre_verifier_tau: float
    frugalgpt_policy: Path
    frugalgpt_strategy: Path
    frugalgpt_scorer_dirs: tuple[Path, ...]
    frugalgpt_score_max_length: int


def load_phase2_package(artifacts_dir: str | Path) -> Phase2Package:
    """Validate the package fail-closed, then return its paths and calibration."""
    root = Path(artifacts_dir).resolve()
    summary = validate_phase2_artifacts(root)
    if summary.get("status") != "valid" or summary.get("artifact_hashes_verified") is not True:
        raise ArtifactValidationError("artifact package did not pass the Phase 2 validator")
    provenance = json.loads((root / "provenance.json").read_text(encoding="utf-8"))
    calibration: dict[str, Any] = provenance["calibration"]
    return Phase2Package(
        root=root,
        rows=dict(provenance["rows"]),
        lre_router_dir=root / "lre-router",
        lre_verifier_dir=root / "lre-verifier",
        lre_router_alpha=float(calibration["lre_router_alpha"]),
        lre_cascade_alpha=float(calibration["lre_cascade_alpha"]),
        lre_verifier_tau=float(calibration["lre_verifier_tau"]),
        frugalgpt_policy=root / "frugalgpt-policy.json",
        frugalgpt_strategy=root / "frugalgpt-strategy.json",
        frugalgpt_scorer_dirs=(root / "frugalgpt-scorers" / "candidate-0",
                               root / "frugalgpt-scorers" / "candidate-1"),
        frugalgpt_score_max_length=int(provenance["training_config"]["frugalgpt_score"]["max_length"]),
    )


def configure_frugalgpt_score_context_limit(score: Any, package: Phase2Package) -> Any:
    """Apply the validated training truncation limit to a native Score tokenizer.

    FrugalGPT's native Score.predict uses tokenizer.model_max_length when it
    truncates without an explicit max_length. Aligning this value avoids a
    train/inference context-length mismatch for bounded Phase 2 scorers.
    """
    tokenizer = getattr(score, "tokenizer", None)
    if tokenizer is None or not hasattr(tokenizer, "model_max_length"):
        raise TypeError("native FrugalGPT Score must expose a tokenizer with model_max_length")
    tokenizer.model_max_length = package.frugalgpt_score_max_length
    return score


def lre_bindings(
    package: Phase2Package,
    *,
    query_embedding: Iterable[float],
    answer_embedder: Callable[[str], Any],
) -> LREBindings:
    """Build LREBindings for the joint LRE cascade path from a validated package.

    Model IDs come from the frozen pair, so the registry used with these bindings
    must register exactly those two models.
    """
    return LREBindings(
        query_embedding=tuple(query_embedding),
        answer_embedder=answer_embedder,
        router_artifact_dir=str(package.lre_router_dir),
        verifier_artifact_dir=str(package.lre_verifier_dir),
        weak_model_id=EXPECTED_MODEL_PAIR["weak"],
        strong_model_id=EXPECTED_MODEL_PAIR["strong"],
        alpha=package.lre_cascade_alpha,
        tau=package.lre_verifier_tau,
    )
