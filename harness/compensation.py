"""Pure reversibility-aware compensation policy.

The planner classifies what may be attempted; it never performs external or
filesystem side effects and never claims that an operation was undone.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ReversibilityClass = Literal["R0", "R1", "R2", "R3"]
CompensationAction = Literal[
    "manual_reconciliation",
    "blocked",
    "invoke_compensator",
    "apply_three_way_merge",
    "retry_idempotent",
    "refuse",
]


@dataclass(frozen=True)
class CompensationRequest:
    """Evidence required to decide whether a compensating action is safe."""

    operation_id: str
    reversibility_class: str
    explicit_authorization: bool = False
    compensator_available: bool = False
    base_version: str | None = None
    observed_post_write_version: str | None = None
    current_version: str | None = None
    three_way_merge_safe: bool = False
    idempotency_key: str | None = None
    idempotency_contract_verified: bool = False
    external_effect_reference: str | None = None


@dataclass(frozen=True)
class CompensationDecision:
    """Auditable plan; allowed means only that a caller may perform the action."""

    operation_id: str
    action: CompensationAction
    allowed: bool
    reason: str
    unresolved_external_effect: bool


def decide_compensation(request: CompensationRequest) -> CompensationDecision:
    """Return a fail-closed compensation plan without executing it.

    R0 is never automatically reversible. R1 requires an available distinct
    compensator and explicit authorization. R2 requires version lineage, a
    conflict-free three-way merge and explicit authorization. R3 permits only
    a retry protected by a verified idempotency contract and key; it is not
    treated as undo.
    """
    if not isinstance(request, CompensationRequest):
        raise TypeError("request must be a CompensationRequest")
    if not isinstance(request.operation_id, str) or not request.operation_id.strip():
        raise ValueError("operation_id must be a non-empty string")
    for field_name in (
        "explicit_authorization",
        "compensator_available",
        "three_way_merge_safe",
        "idempotency_contract_verified",
    ):
        if type(getattr(request, field_name)) is not bool:
            raise ValueError(f"{field_name} must be a boolean")

    reversibility = request.reversibility_class
    unresolved = bool(request.external_effect_reference)

    def result(action: CompensationAction, allowed: bool, reason: str) -> CompensationDecision:
        return CompensationDecision(
            operation_id=request.operation_id,
            action=action,
            allowed=allowed,
            reason=reason,
            unresolved_external_effect=unresolved,
        )

    if reversibility == "R0":
        return result(
            "manual_reconciliation", False,
            "irreversible_effect_not_automatically_compensated",
        )

    if reversibility == "R1":
        if not request.compensator_available:
            return result("blocked", False, "no_verified_compensator")
        if not request.explicit_authorization:
            return result("blocked", False, "explicit_authorization_required")
        return result("invoke_compensator", True, "authorized_distinct_compensator")

    if reversibility == "R2":
        versions = (
            request.base_version,
            request.observed_post_write_version,
            request.current_version,
        )
        if any(not isinstance(value, str) or not value.strip() for value in versions):
            return result("refuse", False, "missing_version_lineage")
        if not request.three_way_merge_safe:
            return result("refuse", False, "three_way_merge_conflict_or_unverified")
        if not request.explicit_authorization:
            return result("blocked", False, "explicit_authorization_required")
        return result("apply_three_way_merge", True, "authorized_conflict_free_three_way_merge")

    if reversibility == "R3":
        if not request.idempotency_contract_verified or not (
            isinstance(request.idempotency_key, str) and request.idempotency_key.strip()
        ):
            return result("refuse", False, "verified_idempotency_contract_and_key_required")
        if not request.explicit_authorization:
            return result("blocked", False, "explicit_authorization_required")
        return result("retry_idempotent", True, "authorized_retry_within_idempotency_scope")

    return result("refuse", False, "unknown_reversibility_class")
