"""SQLite implementation of the governed memory store (standard library only).

Guarantees, all enforced here and covered by tests:

- Keys are unique *within a scope*. The same key may exist in two scopes without
  any interaction between them.
- A write that would overwrite an existing key is refused (``MemoryConflictError``).
  Updates use supersession: write a new key that names the old one.
- Supersession must target an active entry in the same scope. Cross-scope
  supersession is refused (``MemoryScopeError``). The old entry is kept, with a
  pointer to its successor, so the audit trail survives.
- Freshness is a TTL: an entry older than ``freshness_seconds`` is excluded from
  lookup and from retrieval. It is not deleted.
- Deletion is soft and idempotent. Inactive records can still be read explicitly.
- Every entry carries a source reference, a scope, a timestamp and a confidence.

The file database persists across connections, so sessions can be tested by closing
a store and reopening it.
"""
from __future__ import annotations

import json
import sqlite3
import threading

from .interface import MemoryConflictError, MemoryEntry, MemoryScopeError, check_scope

SCHEMA_VERSION = 2

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_meta(version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS memory(
    scope TEXT NOT NULL,
    key TEXT NOT NULL,
    value TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    timestamp REAL NOT NULL,
    confidence REAL NOT NULL,
    freshness_seconds REAL,
    embedding TEXT,
    supersedes TEXT,
    superseded_by TEXT,
    deleted INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (scope, key)
);
"""


class SQLiteEkvMemory:
    """Governed external key-value memory. Embeddings are supplied by the caller."""

    def __init__(self, database: str = ":memory:") -> None:
        self._lock = threading.RLock()
        self._db = sqlite3.connect(database, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            with self._db:
                self._db.executescript(_SCHEMA)
                row = self._db.execute("SELECT version FROM memory_meta").fetchone()
                if row is None:
                    self._db.execute("INSERT INTO memory_meta(version) VALUES (?)", (SCHEMA_VERSION,))
                elif row["version"] != SCHEMA_VERSION:
                    raise MemoryStoreSchemaError(f"unsupported memory schema version {row['version']}")
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> "SQLiteEkvMemory":
        return self

    def __exit__(self, *_exc: object) -> None:
        # Close even when the block raised: an open connection keeps the database
        # file locked on Windows and leaks a ResourceWarning everywhere.
        self.close()

    # -- writes ---------------------------------------------------------------

    def put(self, entry: MemoryEntry) -> None:
        with self._lock, self._db:
            exists = self._db.execute(
                "SELECT 1 FROM memory WHERE scope=? AND key=?", (entry.scope, entry.key)
            ).fetchone()
            if exists is not None:
                raise MemoryConflictError(
                    f"key {entry.key!r} already exists in scope {entry.scope!r}; use supersession to update it"
                )
            if entry.supersedes is not None:
                target = self._db.execute(
                    "SELECT superseded_by, deleted FROM memory WHERE scope=? AND key=?",
                    (entry.scope, entry.supersedes),
                ).fetchone()
                if target is None or target["deleted"] or target["superseded_by"] is not None:
                    raise MemoryScopeError(
                        f"supersession target {entry.supersedes!r} is not an active entry in scope {entry.scope!r}"
                    )
                self._db.execute(
                    "UPDATE memory SET superseded_by=? WHERE scope=? AND key=?",
                    (entry.key, entry.scope, entry.supersedes),
                )
            self._db.execute(
                "INSERT INTO memory(scope,key,value,source_ref,timestamp,confidence,freshness_seconds,"
                "embedding,supersedes,superseded_by,deleted) VALUES (?,?,?,?,?,?,?,?,?,NULL,0)",
                (entry.scope, entry.key, entry.value, entry.source_ref, entry.timestamp, float(entry.confidence),
                 entry.freshness_seconds,
                 json.dumps(list(entry.embedding)) if entry.embedding is not None else None,
                 entry.supersedes),
            )

    def delete(self, scope: str, key: str) -> bool:
        check_scope(scope)
        with self._lock, self._db:
            cursor = self._db.execute(
                "UPDATE memory SET deleted=1 WHERE scope=? AND key=? AND deleted=0", (scope, key)
            )
            return cursor.rowcount == 1

    # -- reads ----------------------------------------------------------------

    def get(self, scope: str, key: str, *, now: float, include_inactive: bool = False) -> MemoryEntry | None:
        check_scope(scope)
        with self._lock:
            row = self._db.execute("SELECT * FROM memory WHERE scope=? AND key=?", (scope, key)).fetchone()
        if row is None:
            return None
        if include_inactive:
            return _entry(row)
        if row["deleted"] or row["superseded_by"] is not None or _stale(row, now):
            return None
        return _entry(row)

    def active_entries(self, scope: str, *, now: float) -> list[MemoryEntry]:
        """Entries a strategy may rank: same scope, not deleted, not superseded, not stale."""
        check_scope(scope)
        with self._lock:
            rows = self._db.execute(
                "SELECT * FROM memory WHERE scope=? AND deleted=0 AND superseded_by IS NULL ORDER BY key",
                (scope,),
            ).fetchall()
        return [_entry(row) for row in rows if not _stale(row, now)]

    def history(self, scope: str) -> list[MemoryEntry]:
        """Every record in a scope, including inactive ones. For audit only."""
        check_scope(scope)
        with self._lock:
            rows = self._db.execute("SELECT * FROM memory WHERE scope=? ORDER BY key", (scope,)).fetchall()
        return [_entry(row) for row in rows]

    def storage_bytes(self) -> dict[str, int]:
        """Deterministic content accounting: UTF-8 bytes of stored text, and of embeddings."""
        with self._lock:
            content = self._db.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(scope AS BLOB))+LENGTH(CAST(key AS BLOB))"
                "+LENGTH(CAST(value AS BLOB))+LENGTH(CAST(source_ref AS BLOB))"
                "+COALESCE(LENGTH(CAST(supersedes AS BLOB)),0)),0) FROM memory"
            ).fetchone()[0]
            embeddings = self._db.execute(
                "SELECT COALESCE(SUM(LENGTH(CAST(embedding AS BLOB))),0) FROM memory"
            ).fetchone()[0]
        return {"content_bytes": int(content), "embedding_bytes": int(embeddings)}


class MemoryStoreSchemaError(RuntimeError):
    """The database was written by an incompatible schema version. It is refused, not migrated silently."""


def _stale(row: sqlite3.Row, now: float) -> bool:
    ttl = row["freshness_seconds"]
    return ttl is not None and now > row["timestamp"] + ttl


def _entry(row: sqlite3.Row) -> MemoryEntry:
    return MemoryEntry(
        scope=row["scope"], key=row["key"], value=row["value"], source_ref=row["source_ref"],
        timestamp=row["timestamp"], confidence=row["confidence"], freshness_seconds=row["freshness_seconds"],
        embedding=tuple(json.loads(row["embedding"])) if row["embedding"] else None,
        supersedes=row["supersedes"],
    )
