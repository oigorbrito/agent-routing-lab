"""Fail-closed evidence and file-scope gate for repository-changing work."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal, Sequence

EvidenceRelation = Literal["supports", "refutes", "insufficient"]
PremiseStatus = Literal["verified", "contradicted", "insufficient"]
GateStatus = Literal["pass", "blocked"]

@dataclass(frozen=True)
class EvidenceRef:
    evidence_id: str
    source: str
    excerpt: str
    relation: EvidenceRelation

@dataclass(frozen=True)
class Premise:
    premise_id: str
    statement: str
    evidence: tuple[EvidenceRef, ...]

@dataclass(frozen=True)
class PremiseDecision:
    premise_id: str
    statement: str
    status: PremiseStatus
    evidence_ids: tuple[str, ...]
    reason: str

@dataclass(frozen=True)
class PremiseGateResult:
    status: GateStatus
    decisions: tuple[PremiseDecision, ...]

@dataclass(frozen=True)
class ScopeGateResult:
    status: GateStatus
    changed_paths: tuple[str, ...]
    out_of_scope_paths: tuple[str, ...]

@dataclass(frozen=True)
class ChangeAuthorization:
    status: GateStatus
    premises: PremiseGateResult
    scope: ScopeGateResult

    @property
    def allowed(self) -> bool:
        return self.status == "pass"

def _required_text(value: str, field: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string")
    return value.strip()

def verify_premises(premises: Sequence[Premise]) -> PremiseGateResult:
    """Require supporting evidence; any refutation or uncertainty blocks."""
    if not premises:
        raise ValueError("at least one material premise is required")
    seen_ids: set[str] = set()
    decisions: list[PremiseDecision] = []
    for premise in premises:
        pid = _required_text(premise.premise_id, "premise_id")
        statement = _required_text(premise.statement, "premise statement")
        if pid in seen_ids:
            raise ValueError(f"duplicate premise_id: {pid}")
        seen_ids.add(pid)
        if not premise.evidence:
            raise ValueError(f"premise {pid!r} has no evidence")
        evidence_ids: list[str] = []
        local_ids: set[str] = set()
        relations: set[str] = set()
        for item in premise.evidence:
            eid = _required_text(item.evidence_id, "evidence_id")
            _required_text(item.source, "evidence source")
            _required_text(item.excerpt, "evidence excerpt")
            if eid in local_ids:
                raise ValueError(f"duplicate evidence_id {eid!r} for premise {pid!r}")
            local_ids.add(eid)
            if item.relation not in ("supports", "refutes", "insufficient"):
                raise ValueError(f"invalid evidence relation: {item.relation!r}")
            evidence_ids.append(eid)
            relations.add(item.relation)
        if "refutes" in relations:
            premise_status: PremiseStatus = "contradicted"
            reason = "at least one evidence item refutes the premise"
        elif "insufficient" in relations or "supports" not in relations:
            premise_status = "insufficient"
            reason = "evidence is missing, inconclusive, or explicitly insufficient"
        else:
            premise_status = "verified"
            reason = "all cited evidence supports the premise"
        decisions.append(PremiseDecision(pid, statement, premise_status, tuple(evidence_ids), reason))
    status: GateStatus = "pass" if all(x.status == "verified" for x in decisions) else "blocked"
    return PremiseGateResult(status, tuple(decisions))

def _normalize_repo_path(path: str, field: str) -> str:
    value = _required_text(path, field)
    if value.startswith("/") or "\\" in value:
        raise ValueError(f"{field} must be a repository-relative POSIX path")
    parts = value.rstrip("/").split("/")
    if any(part in ("", ".", "..") for part in parts):
        raise ValueError(f"{field} contains an unsafe path segment")
    return "/".join(parts)

def check_change_scope(changed_paths: Sequence[str], allowed_paths: Sequence[str]) -> ScopeGateResult:
    """Allow exact files or descendants of explicitly allowed directories."""
    if not changed_paths:
        raise ValueError("at least one changed path is required")
    if not allowed_paths:
        raise ValueError("at least one allowed path is required")
    changed = tuple(dict.fromkeys(_normalize_repo_path(p, "changed path") for p in changed_paths))
    exact: set[str] = set()
    directories = tuple(_normalize_repo_path(p, "allowed path") for p in allowed_paths if p.endswith("/"))
    for path in allowed_paths:
        if not path.endswith("/"):
            exact.add(_normalize_repo_path(path, "allowed path"))
    outside = tuple(p for p in changed if p not in exact and not any(p.startswith(d + "/") for d in directories))
    return ScopeGateResult("blocked" if outside else "pass", changed, outside)

def authorize_repository_change(premises: Sequence[Premise], *, changed_paths: Sequence[str], allowed_paths: Sequence[str]) -> ChangeAuthorization:
    """Authorize only when every material premise and every changed path passes."""
    premise_result = verify_premises(premises)
    scope_result = check_change_scope(changed_paths, allowed_paths)
    status: GateStatus = "pass" if premise_result.status == "pass" and scope_result.status == "pass" else "blocked"
    return ChangeAuthorization(status, premise_result, scope_result)
