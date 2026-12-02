"""Pure, conservative serial-versus-parallel scheduling policy.

This module estimates whether parallel execution is likely to repay its
coordination and contention costs. It does not start tasks or create agents.
"""
from __future__ import annotations

from dataclasses import dataclass
import math


@dataclass(frozen=True)
class ParallelismDecision:
    """Auditable result of one scheduling decision."""

    parallel: bool
    estimated_ratio: float | None
    alpha: float
    reason: str


def choose_execution_mode(
    *,
    serial_seconds: float | None,
    parallel_critical_path_seconds: float | None,
    coordination_seconds: float | None,
    contention_penalty_seconds: float | None,
    alpha: float,
) -> ParallelismDecision:
    """Choose parallel only when estimated benefit strictly exceeds alpha.

    The ratio is serial work divided by parallel critical-path time plus
    coordination and contention/recovery penalties. Missing estimates fall
    back to serial; invalid supplied values raise ValueError. No LLM call or
    task dispatch occurs here.
    """
    if isinstance(alpha, bool) or not isinstance(alpha, (int, float)):
        raise ValueError("alpha must be a finite number greater than 1")
    alpha = float(alpha)
    if not math.isfinite(alpha) or alpha <= 1.0:
        raise ValueError("alpha must be a finite number greater than 1")

    estimates = {
        "serial_seconds": serial_seconds,
        "parallel_critical_path_seconds": parallel_critical_path_seconds,
        "coordination_seconds": coordination_seconds,
        "contention_penalty_seconds": contention_penalty_seconds,
    }
    missing = [name for name, value in estimates.items() if value is None]
    if missing:
        return ParallelismDecision(
            parallel=False,
            estimated_ratio=None,
            alpha=alpha,
            reason="missing_estimate_serial_fallback:" + ",".join(missing),
        )

    normalized: dict[str, float] = {}
    for name, value in estimates.items():
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{name} must be a finite non-negative number")
        number = float(value)
        if not math.isfinite(number) or number < 0:
            raise ValueError(f"{name} must be a finite non-negative number")
        normalized[name] = number

    serial = normalized["serial_seconds"]
    parallel_base = normalized["parallel_critical_path_seconds"]
    overhead = normalized["coordination_seconds"] + normalized["contention_penalty_seconds"]
    denominator = parallel_base + overhead
    if serial <= 0:
        raise ValueError("serial_seconds must be greater than zero")
    if parallel_base <= 0 or denominator <= 0 or not math.isfinite(denominator):
        raise ValueError("parallel critical-path time and total overhead must have a finite positive sum")

    ratio = serial / denominator
    if not math.isfinite(ratio):
        raise ValueError("estimated benefit ratio is not finite")
    should_parallelize = ratio > alpha
    return ParallelismDecision(
        parallel=should_parallelize,
        estimated_ratio=ratio,
        alpha=alpha,
        reason=(
            "estimated_benefit_exceeds_margin"
            if should_parallelize
            else "benefit_does_not_exceed_margin_serial_fallback"
        ),
    )
