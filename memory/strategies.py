"""Retrieval strategies over any ``MemoryStore``. They rank only active, in-scope entries.

``LexicalRetriever`` is the *reference* strategy: a transparent word-coverage score
with no embeddings. ``DenseRetriever`` ranks by cosine similarity over caller-supplied
embeddings. Neither is the one true method. They exist to be compared under identical
governance, scope and TTL, on identical sessions.
"""
from __future__ import annotations

import math
import re
from typing import Sequence

from .interface import Hit, MemoryStore, check_scope, check_vector, rank

_WORD = re.compile(r"[a-z0-9]+")


def tokens(text: str) -> frozenset[str]:
    return frozenset(_WORD.findall(text.lower()))


class LexicalRetriever:
    """Reference strategy. Score = fraction of query words present in the entry value."""

    name = "lexical_reference"

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    def retrieve(self, scope: str, text: str, *, k: int, now: float) -> list[Hit]:
        check_scope(scope)
        query = tokens(text)
        if not query:
            return []
        scored = []
        for entry in self._store.active_entries(scope, now=now):
            overlap = len(query & tokens(entry.value))
            if overlap:
                scored.append((overlap / len(query), entry))
        return rank(scored, k)


class DenseRetriever:
    """Cosine similarity over embeddings supplied by the caller. Entries without a matching dimension are skipped."""

    name = "dense_cosine"

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    def retrieve(self, scope: str, embedding: Sequence[float], *, k: int, now: float) -> list[Hit]:
        check_scope(scope)
        query = check_vector(embedding)
        query_norm = math.sqrt(sum(x * x for x in query))
        scored = []
        for entry in self._store.active_entries(scope, now=now):
            if entry.embedding is None or len(entry.embedding) != len(query):
                continue
            vector_norm = math.sqrt(sum(x * x for x in entry.embedding))
            denominator = query_norm * vector_norm
            if denominator == 0.0:
                continue
            dot = math.fsum(a * b for a, b in zip(query, entry.embedding, strict=True))
            scored.append((dot / denominator, entry))
        return rank(scored, k)
