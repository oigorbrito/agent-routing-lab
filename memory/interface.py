"""Replaceable memory interface: storage, governance and retrieval are separate concerns.

A ``MemoryStore`` owns governed state: provenance, scope, freshness, supersession
and soft deletion. A retrieval strategy only ranks the active entries it is given.
Any store can be replaced without touching the strategies, and any strategy can
run against any store. Nothing in the runtime depends on this package by default.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, Protocol, Sequence


class MemoryStoreError(Exception):
    """Base class for memory errors. Named with a trailing underscore to avoid shadowing."""


class MemoryValidationError(MemoryStoreError, ValueError):
    """Invalid entry or query. Nothing is written."""


class MemoryConflictError(MemoryStoreError):
    """A write would silently overwrite an existing key in the same scope. Refused."""


class MemoryScopeError(MemoryStoreError, KeyError):
    """A supersession target is missing, inactive, or lies in another scope. Refused."""


@dataclass(frozen=True)
class MemoryEntry:
    scope: str
    key: str
    value: str
    source_ref: str
    timestamp: float
    confidence: float
    freshness_seconds: float | None = None
    embedding: tuple[float, ...] | None = None
    supersedes: str | None = None

    def __post_init__(self) -> None:
        for name in ("scope", "key", "value", "source_ref"):
            text = getattr(self, name)
            if not isinstance(text, str) or not text.strip():
                raise MemoryValidationError(f"{name} must be a non-empty string")
        if not math.isfinite(self.timestamp):
            raise MemoryValidationError("timestamp must be finite")
        if not isinstance(self.confidence, (int, float)) or isinstance(self.confidence, bool) \
                or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise MemoryValidationError("confidence must be a finite number in [0, 1]")
        if self.freshness_seconds is not None and (not math.isfinite(self.freshness_seconds)
                                                   or self.freshness_seconds < 0):
            raise MemoryValidationError("freshness_seconds must be finite and non-negative")
        if self.embedding is not None:
            if not self.embedding or any(not math.isfinite(x) for x in self.embedding):
                raise MemoryValidationError("embedding must be a non-empty finite vector")
        if self.supersedes is not None and self.supersedes == self.key:
            raise MemoryValidationError("an entry cannot supersede itself")

    def is_stale(self, now: float) -> bool:
        return self.freshness_seconds is not None and now > self.timestamp + self.freshness_seconds


@dataclass(frozen=True)
class Hit:
    entry: MemoryEntry
    score: float


class MemoryStore(Protocol):
    """Governed storage. Every method is scoped; no method reads across scopes."""

    def put(self, entry: MemoryEntry) -> None: ...

    def get(self, scope: str, key: str, *, now: float, include_inactive: bool = False) -> MemoryEntry | None: ...

    def active_entries(self, scope: str, *, now: float) -> list[MemoryEntry]: ...

    def delete(self, scope: str, key: str) -> bool: ...

    def close(self) -> None: ...


def rank(hits: Iterable[tuple[float, MemoryEntry]], k: int) -> list[Hit]:
    """Deterministic ranking: score, then confidence, then recency, then key."""
    if isinstance(k, bool) or not isinstance(k, int) or k < 1:
        raise MemoryValidationError("k must be a positive integer")
    ordered = sorted(
        hits,
        key=lambda item: (-item[0], -item[1].confidence, -item[1].timestamp, item[1].scope, item[1].key),
    )
    return [Hit(entry=entry, score=score) for score, entry in ordered[:k]]


def check_scope(scope: str) -> None:
    if not isinstance(scope, str) or not scope.strip():
        raise MemoryValidationError("scope must be a non-empty string")


def check_vector(vector: Sequence[float]) -> tuple[float, ...]:
    values = tuple(float(x) for x in vector)
    if not values or any(not math.isfinite(x) for x in values):
        raise MemoryValidationError("query embedding must be a non-empty finite vector")
    return values
