"""Replaceable external memory: governed store interface, SQLite implementation, retrieval strategies.

Nothing in the runtime imports this package. It is opt-in and is not the default.
"""
from .ekv import SQLiteEkvMemory
from .interface import (
    Hit, MemoryConflictError, MemoryEntry, MemoryScopeError, MemoryStore, MemoryStoreError,
    MemoryValidationError,
)
from .strategies import DenseRetriever, LexicalRetriever

__all__ = [
    "DenseRetriever", "Hit", "LexicalRetriever", "MemoryConflictError", "MemoryEntry",
    "MemoryScopeError", "MemoryStore", "MemoryStoreError", "MemoryValidationError", "SQLiteEkvMemory",
]
