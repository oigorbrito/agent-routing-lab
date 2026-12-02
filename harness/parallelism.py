"""Pure, conservative serial-versus-parallel scheduling policy.

This module estimates whether parallel execution is likely to repay its
coordination and contention costs. It does not start tasks or create agents.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
import math


@dataclass(frozen=True)
class ParallelismDecision:
    """Auditable result of one scheduling decision."""

    parallel: bool
    estimated_ratio: float | None
    alpha: float
    reason: str


@dataclass(frozen=True)
class ParallelWorkUnit:
    """One proposed member of a concurrently executable work layer.

    Resource names are caller-defined stable identifiers (for example,
    normalized repository paths or shared service names). Dependencies outside
    the proposed layer must be explicitly listed as completed.
    """

    unit_id: str
    depends_on: tuple[str, ...] = ()
    reads: tuple[str, ...] = ()
    writes: tuple[str, ...] = ()


@dataclass(frozen=True)
class WorkUnitAssessment:
    """Fail-closed assessment of whether a proposed layer is independent."""

    parallel_safe: bool
    reason: str
    conflicts: tuple[str, ...] = ()


def assess_parallel_work_units(
    units: Sequence[ParallelWorkUnit],
    *,
    completed_dependencies: Iterable[str] = (),
) -> WorkUnitAssessment:
    """Check dependency readiness and read/write conflicts for one layer.

    A candidate layer needs at least two distinct work units. Every declared
    dependency must either be in completed_dependencies or refer to another
    candidate unit; an intra-layer dependency means the batch is not
    concurrently executable. Unknown dependencies, malformed metadata,
    duplicate IDs, and shared-resource write conflicts fail closed.
    """
    if isinstance(units, (str, bytes)) or not isinstance(units, Sequence):
        raise TypeError("units must be a sequence of ParallelWorkUnit values")
    if len(units) < 2:
        return WorkUnitAssessment(False, "fewer_than_two_work_units")

    if isinstance(completed_dependencies, (str, bytes)):
        raise TypeError("completed_dependencies must be an iterable of IDs")
    completed = set(completed_dependencies)
    if any(not isinstance(value, str) or not value.strip() for value in completed):
        raise ValueError("completed dependency IDs must be non-empty strings")

    by_id: dict[str, ParallelWorkUnit] = {}
    for unit in units:
        if not isinstance(unit, ParallelWorkUnit):
            raise TypeError("every unit must be a ParallelWorkUnit")
        if not isinstance(unit.unit_id, str) or not unit.unit_id.strip():
            raise ValueError("work unit IDs must be non-empty strings")
        if unit.unit_id in by_id:
            return WorkUnitAssessment(
                False, "duplicate_work_unit_id", (unit.unit_id,)
            )
        by_id[unit.unit_id] = unit

        for field_name, values in (
            ("depends_on", unit.depends_on),
            ("reads", unit.reads),
            ("writes", unit.writes),
        ):
            if isinstance(values, (str, bytes)) or not isinstance(values, (tuple, list, set, frozenset)):
                raise TypeError(f"{unit.unit_id}.{field_name} must be a collection of resource IDs")
            if any(not isinstance(value, str) or not value.strip() for value in values):
                raise ValueError(f"{unit.unit_id}.{field_name} contains an empty or invalid ID")
            if len(values) != len(set(values)):
                raise ValueError(f"{unit.unit_id}.{field_name} contains duplicates")

    unit_ids = set(by_id)
    conflicts: list[str] = []
    for unit in units:
        for dependency in unit.depends_on:
            if dependency in unit_ids:
                conflicts.append(f"dependency_within_layer:{unit.unit_id}->{dependency}")
            elif dependency not in completed:
                conflicts.append(f"unresolved_dependency:{unit.unit_id}->{dependency}")

    ordered = sorted(units, key=lambda item: item.unit_id)
    for index, left in enumerate(ordered):
        left_reads, left_writes = set(left.reads), set(left.writes)
        for right in ordered[index + 1:]:
            right_reads, right_writes = set(right.reads), set(right.writes)
            write_conflicts = (left_writes & (right_reads | right_writes)) | (
                right_writes & left_reads
            )
            for resource in sorted(write_conflicts):
                conflicts.append(
                    f"resource_conflict:{left.unit_id}:{right.unit_id}:{resource}"
                )

    if conflicts:
        stable = tuple(sorted(set(conflicts)))
        return WorkUnitAssessment(False, "parallel_safety_gate_failed", stable)
    return WorkUnitAssessment(True, "independent_ready_work_units")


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


def choose_layer_execution_mode(
    *,
    work_units: Sequence[ParallelWorkUnit],
    completed_dependencies: Iterable[str] = (),
    serial_seconds: float | None,
    parallel_critical_path_seconds: float | None,
    coordination_seconds: float | None,
    contention_penalty_seconds: float | None,
    alpha: float,
) -> ParallelismDecision:
    """Apply dependency/resource safety before the analytical speedup gate."""
    estimate = choose_execution_mode(
        serial_seconds=serial_seconds,
        parallel_critical_path_seconds=parallel_critical_path_seconds,
        coordination_seconds=coordination_seconds,
        contention_penalty_seconds=contention_penalty_seconds,
        alpha=alpha,
    )
    safety = assess_parallel_work_units(
        work_units, completed_dependencies=completed_dependencies
    )
    if not safety.parallel_safe:
        return replace(
            estimate,
            parallel=False,
            reason=f"{safety.reason}:" + ",".join(safety.conflicts),
        )
    return estimate
