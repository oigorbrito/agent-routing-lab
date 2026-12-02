"""Pure reversibility-aware compensation policy.

The planner classifies what may be attempted; it never performs external or
filesystem side effects and never claims that an operation was undone.
Safety-relevant facts must be supplied as evidence objects, not as bare claims.
"""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from harness.recovery import three_way_merge_text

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
class MergeInputs:
    """Texts from which the merge plan is derived inside decide_compensation.

    The plan is never accepted as a caller-built object, so a caller cannot
    claim a merge result it did not compute.
    """

    base_text: str
    agent_text: str
    current_text: str


@dataclass(frozen=True)
class CompensationRequest:
    """Evidence required to decide whether a compensating action is safe.

    compensator_id must be listed in compensator_registry as reversing exactly
    operation_id. The registry is supplied by the caller and must come from a
    trusted source; this module does not discover or verify compensators.
    """

    operation_id: str
    reversibility_class: str
    explicit_authorization: bool = False
    compensator_id: str | None = None
    compensator_registry: Mapping[str, str] = field(default_factory=dict)
    base_version: str | None = None
    observed_post_write_version: str | None = None
    current_version: str | None = None
    merge_inputs: MergeInputs | None = None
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

    R0 is never automatically reversible. R1 requires a verified compensator
    distinct from the original operation and explicit authorization. R2
    requires version lineage, a merge derived from MergeInputs that is safe to apply and explicit
    authorization. R3 permits only a retry protected by a verified idempotency
    contract and key; it is not treated as undo.
    """
    if not isinstance(request, CompensationRequest):
        raise TypeError("request must be a CompensationRequest")
    if not isinstance(request.operation_id, str) or not request.operation_id.strip():
        raise ValueError("operation_id must be a non-empty string")
    for field_name in ("explicit_authorization", "idempotency_contract_verified"):
        if type(getattr(request, field_name)) is not bool:
            raise ValueError(f"{field_name} must be a boolean")
    if request.merge_inputs is not None and not isinstance(request.merge_inputs, MergeInputs):
        raise TypeError("merge_inputs must be a MergeInputs or None")
    if not isinstance(request.compensator_registry, Mapping):
        raise TypeError("compensator_registry must be a mapping")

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
        compensator = request.compensator_id
        if not isinstance(compensator, str) or not compensator.strip():
            return result("blocked", False, "no_verified_compensator")
        if compensator == request.operation_id:
            return result("blocked", False, "compensator_not_distinct_from_operation")
        if request.compensator_registry.get(compensator) != request.operation_id:
            return result("blocked", False, "compensator_not_registered_for_operation")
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
        if request.merge_inputs is None:
            return result("refuse", False, "merge_evidence_required")
        plan = three_way_merge_text(
            base_text=request.merge_inputs.base_text,
            agent_text=request.merge_inputs.agent_text,
            current_text=request.merge_inputs.current_text,
        )
        if not plan.safe_to_apply:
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
