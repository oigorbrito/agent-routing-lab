"""SQLite-backed external key-value memory with provenance and vector retrieval."""
from __future__ import annotations

from dataclasses import dataclass
import json
import math
import sqlite3
import time
from typing import Iterable


@dataclass(frozen=True)
class MemoryEntry:
    key: str
    value: str
    source_ref: str
    scope: str
    timestamp: float
    confidence: float
    freshness_seconds: float | None = None
    embedding: tuple[float, ...] | None = None
    supersedes_key: str | None = None


class SQLiteEkvMemory:
    """Small replaceable store; embedding generation is deliberately caller-owned."""

    def __init__(self, database: str = ":memory:") -> None:
        self._db = sqlite3.connect(database)
        self._db.row_factory = sqlite3.Row
        self._db.execute("""
            CREATE TABLE IF NOT EXISTS memory (
                key TEXT PRIMARY KEY, value TEXT NOT NULL, source_ref TEXT NOT NULL,
                scope TEXT NOT NULL, timestamp REAL NOT NULL, confidence REAL NOT NULL,
                freshness_seconds REAL, embedding TEXT, superseded INTEGER NOT NULL DEFAULT 0,
                deleted INTEGER NOT NULL DEFAULT 0
            )
        """)
        self._db.commit()

    def close(self) -> None:
        self._db.close()

    def put(self, entry: MemoryEntry) -> None:
        if not entry.key.strip() or not entry.value.strip() or not entry.source_ref.strip() or not entry.scope.strip():
            raise ValueError("key, value, source_ref and scope must be non-empty")
        if not math.isfinite(entry.timestamp) or not math.isfinite(entry.confidence) or not 0 <= entry.confidence <= 1:
            raise ValueError("timestamp must be finite and confidence must be between 0 and 1")
        if entry.freshness_seconds is not None and (not math.isfinite(entry.freshness_seconds) or entry.freshness_seconds < 0):
            raise ValueError("freshness_seconds must be finite and non-negative")
        if entry.embedding is not None and (not entry.embedding or any(not math.isfinite(x) for x in entry.embedding)):
            raise ValueError("embedding must be a non-empty finite vector")
        if entry.supersedes_key == entry.key:
            raise ValueError("an entry cannot supersede itself")
        with self._db:
            if entry.supersedes_key:
                cursor = self._db.execute(
                    "UPDATE memory SET superseded=1 WHERE key=? AND deleted=0",
                    (entry.supersedes_key,),
                )
                if cursor.rowcount != 1:
                    raise KeyError(f"superseded key not found: {entry.supersedes_key}")
            self._db.execute(
                """INSERT INTO memory
                (key,value,source_ref,scope,timestamp,confidence,freshness_seconds,embedding)
                VALUES (?,?,?,?,?,?,?,?)""",
                (entry.key, entry.value, entry.source_ref, entry.scope, entry.timestamp,
                 entry.confidence, entry.freshness_seconds,
                 json.dumps(entry.embedding) if entry.embedding is not None else None),
            )

    def get(self, key: str, *, include_inactive: bool = False, now: float | None = None) -> MemoryEntry | None:
        row = self._db.execute("SELECT * FROM memory WHERE key=?", (key,)).fetchone()
        if row is None or (not include_inactive and (row["deleted"] or row["superseded"])):
            return None
        if not include_inactive and self._stale(row, time.time() if now is None else now):
            return None
        return self._entry(row)

    def retrieve_dense(self, query_embedding: Iterable[float], *, scope: str, k: int = 5,
                       now: float | None = None) -> list[MemoryEntry]:
        query = tuple(float(x) for x in query_embedding)
        if not query or any(not math.isfinite(x) for x in query) or k < 1:
            raise ValueError("query embedding must be finite/non-empty and k must be positive")
        rows = self._db.execute(
            "SELECT * FROM memory WHERE scope=? AND deleted=0 AND superseded=0 AND embedding IS NOT NULL",
            (scope,),
        ).fetchall()
        ranked = []
        current = time.time() if now is None else now
        for row in rows:
            if self._stale(row, current):
                continue
            vector = tuple(json.loads(row["embedding"]))
            if len(vector) != len(query):
                continue
            denom = math.sqrt(sum(x*x for x in query) * sum(x*x for x in vector))
            score = sum(a*b for a, b in zip(query, vector)) / denom if denom else 0.0
            ranked.append((score, row["timestamp"], self._entry(row)))
        ranked.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in ranked[:k]]

    def delete(self, key: str) -> bool:
        with self._db:
            cursor = self._db.execute("UPDATE memory SET deleted=1 WHERE key=? AND deleted=0", (key,))
            return cursor.rowcount == 1

    @staticmethod
    def _stale(row: sqlite3.Row, now: float) -> bool:
        ttl = row["freshness_seconds"]
        return ttl is not None and now > row["timestamp"] + ttl

    @staticmethod
    def _entry(row: sqlite3.Row) -> MemoryEntry:
        return MemoryEntry(
            key=row["key"], value=row["value"], source_ref=row["source_ref"], scope=row["scope"],
            timestamp=row["timestamp"], confidence=row["confidence"],
            freshness_seconds=row["freshness_seconds"],
            embedding=tuple(json.loads(row["embedding"])) if row["embedding"] else None,
        )
