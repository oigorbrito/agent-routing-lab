"""Versioned, evidence-backed contract for agent-to-agent handoffs."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Sequence

HANDOFF_SCHEMA_VERSION = "1.0"
HandoffStatus = Literal["accepted", "rejected", "blocked", "inconclusive"]
EvidenceRelation = Literal["supports", "refutes", "insufficient"]


@dataclass(frozen=True)
class Evidence:
    evidence_id: str
    source: str
    excerpt: str
    relation: EvidenceRelation = "supports"


@dataclass(frozen=True)
class Premise:
    premise_id: str
    statement: str
    evidence: tuple[Evidence, ...]


@dataclass(frozen=True)
class ValidationRecord:
    command: str
    result: str
    evidence: str


@dataclass(frozen=True)
class AcceptanceCriterion:
    criterion_id: str
    description: str
    met: bool
    evidence: str = ""


@dataclass(frozen=True)
class HandoffContract:
    objective: str
    expected_output: str
    authorized_paths: tuple[str, ...]
    out_of_scope: tuple[str, ...]
    constraints: tuple[str, ...]
    tool_limits: tuple[str, ...]
    premises: tuple[Premise, ...]
    actions_taken: tuple[str, ...]
    artifacts: tuple[str, ...]
    validations: tuple[ValidationRecord, ...]
    acceptance_criteria: tuple[AcceptanceCriterion, ...]
    status: HandoffStatus
    reason: str
    schema_version: str = HANDOFF_SCHEMA_VERSION


@dataclass(frozen=True)
class HandoffDecision:
    accepted: bool
    status: HandoffStatus
    errors: tuple[str, ...]


def _required(value: str, field: str, errors: list[str]) -> None:
    if not isinstance(value, str) or not value.strip():
        errors.append(f"{field} must be non-empty")


def _safe_path(path: str) -> bool:
    if not isinstance(path, str) or not path or path.startswith("/") or "\\" in path:
        return False
    return all(part not in ("", ".", "..") for part in path.rstrip("/").split("/"))


def validate_handoff(contract: HandoffContract) -> HandoffDecision:
    """Validate receiver-facing handoff data; never infer missing evidence."""
    errors: list[str] = []
    if contract.schema_version != HANDOFF_SCHEMA_VERSION:
        errors.append(f"unsupported schema_version: {contract.schema_version!r}")
    if contract.status not in ("accepted", "rejected", "blocked", "inconclusive"):
        errors.append(f"invalid handoff status: {contract.status!r}")
    if not contract.constraints:
        errors.append("constraints must be explicit (use a 'none' entry when unrestricted)")
    if not contract.tool_limits:
        errors.append("tool_limits must be explicit (use a 'none' entry when unrestricted)")
    _required(contract.objective, "objective", errors)
    _required(contract.expected_output, "expected_output", errors)
    _required(contract.reason, "reason", errors)

    if not contract.authorized_paths:
        errors.append("authorized_paths must not be empty")
    for path in contract.authorized_paths + contract.out_of_scope:
        if not _safe_path(path):
            errors.append(f"unsafe repository path: {path!r}")

    if not contract.premises:
        errors.append("at least one premise with evidence is required")
    seen_premises: set[str] = set()
    seen_evidence: set[str] = set()
    for premise in contract.premises:
        _required(premise.premise_id, "premise_id", errors)
        _required(premise.statement, "premise.statement", errors)
        if premise.premise_id in seen_premises:
            errors.append(f"duplicate premise_id: {premise.premise_id}")
        seen_premises.add(premise.premise_id)
        if not premise.evidence:
            errors.append(f"premise {premise.premise_id!r} has no evidence")
        for item in premise.evidence:
            _required(item.evidence_id, "evidence_id", errors)
            if item.evidence_id in seen_evidence:
                errors.append(f"duplicate evidence_id: {item.evidence_id}")
            seen_evidence.add(item.evidence_id)
            _required(item.source, "evidence.source", errors)
            _required(item.excerpt, "evidence.excerpt", errors)
            if item.relation not in ("supports", "refutes", "insufficient"):
                errors.append(f"invalid evidence relation: {item.relation!r}")
            elif item.relation != "supports":
                errors.append(f"premise {premise.premise_id!r} is not fully supported")

    if contract.status == "accepted":
        if not contract.validations:
            errors.append("accepted handoff requires validation records")
        for record in contract.validations:
            _required(record.command, "validation.command", errors)
            _required(record.result, "validation.result", errors)
            _required(record.evidence, "validation.evidence", errors)
            if record.result.strip().lower() not in ("pass", "passed", "success"):
                errors.append(f"validation did not pass: {record.command}")
        if not contract.acceptance_criteria:
            errors.append("accepted handoff requires acceptance criteria")
        for criterion in contract.acceptance_criteria:
            _required(criterion.criterion_id, "criterion_id", errors)
            _required(criterion.description, "criterion.description", errors)
            if not criterion.met or not criterion.evidence.strip():
                errors.append(f"acceptance criterion unmet or unevidenced: {criterion.criterion_id}")

    if contract.status != "accepted" and not contract.reason.strip():
        errors.append("non-accepted handoff requires a reason")

    return HandoffDecision(
        accepted=contract.status == "accepted" and not errors,
        status=contract.status if not errors else "blocked",
        errors=tuple(errors),
    )
