"""Stable, agent- and framework-neutral adapter contract.

Adapters expose one module from an external project without requiring the
external project to become part of this repository's runtime.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol, runtime_checkable


@dataclass(frozen=True)
class AdapterManifest:
    adapter_id: str
    project: str
    module: str
    version: str
    capabilities: tuple[str, ...] = ()
    protocol_version: str = "1"

    def __post_init__(self) -> None:
        for name in ("adapter_id", "project", "module", "version", "protocol_version"):
            if not getattr(self, name).strip():
                raise ValueError(f"{name} must not be empty")
        if len(set(self.capabilities)) != len(self.capabilities):
            raise ValueError("capabilities must be unique")


@dataclass(frozen=True)
class EvaluationRequest:
    input: Mapping[str, Any]
    options: Mapping[str, Any] = field(default_factory=dict)
    request_id: str = ""


@dataclass(frozen=True)
class EvaluationResult:
    output: Mapping[str, Any]
    adapter_id: str
    duration_ms: float
    usage: Mapping[str, Any] = field(default_factory=dict)
    metadata: Mapping[str, Any] = field(default_factory=dict)


@runtime_checkable
class Adapter(Protocol):
    """One independently executable module behind the common contract."""

    @property
    def manifest(self) -> AdapterManifest: ...

    def evaluate(self, request: EvaluationRequest) -> EvaluationResult: ...

    def close(self) -> None: ...
