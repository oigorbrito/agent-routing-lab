"""Local, replaceable persistence for run traces (SQLite by default).

Events are appended one at a time inside transactions, so an interrupted
process leaves a readable partial trace. A run is ``open`` while it is being
recorded, ``complete`` once it is finalized, and ``interrupted`` only after an
explicit ``recover_interrupted()`` call. Nothing is marked interrupted
automatically: a run that is still open in another live process must not be
reclassified.

Payloads are redacted before they are written, a second line of defence after
the recorder.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, TextIO

from .redact import redact

SCHEMA_VERSION = 1
TRACE_STATES = ("open", "complete", "interrupted")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS schema_info(version INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS runs(
    run_id TEXT PRIMARY KEY,
    seq_no INTEGER NOT NULL UNIQUE,
    request_id TEXT NOT NULL,
    weak_model_id TEXT NOT NULL,
    strong_model_id TEXT NOT NULL,
    task_sha256 TEXT NOT NULL,
    task_chars INTEGER NOT NULL,
    trace_state TEXT NOT NULL CHECK (trace_state IN ('open','complete','interrupted')),
    created_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT,
    reason TEXT,
    final_answer TEXT,
    total_cost REAL,
    estimated_total_cost REAL,
    elapsed_ms REAL,
    attempted_calls INTEGER,
    answered_calls INTEGER,
    retry_count INTEGER,
    escalation_count INTEGER,
    input_tokens INTEGER,
    output_tokens INTEGER,
    late_events_discarded INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS events(
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    seq INTEGER NOT NULL,
    kind TEXT NOT NULL,
    ts TEXT NOT NULL,
    call_id TEXT,
    model_id TEXT,
    payload TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);
CREATE TABLE IF NOT EXISTS calls(
    run_id TEXT NOT NULL REFERENCES runs(run_id),
    call_id TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    model_id TEXT NOT NULL,
    tier TEXT NOT NULL,
    outcome TEXT NOT NULL,
    estimated_cost REAL,
    provider_cost REAL,
    cost_source TEXT,
    input_tokens INTEGER,
    output_tokens INTEGER,
    duration_ms REAL,
    error_type TEXT,
    PRIMARY KEY (run_id, call_id)
);
"""


class TraceStoreError(RuntimeError):
    """Raised for invalid store operations, such as writing to a closed run."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


class SqliteRunStore:
    """SQLite implementation of the run-store interface used by the recorder."""

    def __init__(self, path: str | Path = ":memory:", clock: Callable[[], str] | None = None) -> None:
        self._path = str(path)
        self._clock = clock or _utc_now
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.execute("PRAGMA foreign_keys = ON")
        try:
            with self._lock, self._conn:
                self._conn.executescript(_SCHEMA)
                row = self._conn.execute("SELECT version FROM schema_info").fetchone()
                if row is None:
                    self._conn.execute("INSERT INTO schema_info(version) VALUES (?)", (SCHEMA_VERSION,))
                elif row[0] != SCHEMA_VERSION:
                    raise TraceStoreError(f"unsupported trace schema version {row[0]}")
        except BaseException:
            # Never leak the connection (it would keep the database file locked).
            self._conn.close()
            raise

    # -- writes -----------------------------------------------------------------

    def begin_run(self, run_id: str, *, request_id: str, weak_model_id: str, strong_model_id: str,
                  task_sha256: str, task_chars: int) -> None:
        with self._lock, self._conn:
            seq_no = self._conn.execute("SELECT COALESCE(MAX(seq_no), 0) + 1 FROM runs").fetchone()[0]
            self._conn.execute(
                "INSERT INTO runs(run_id, seq_no, request_id, weak_model_id, strong_model_id, "
                "task_sha256, task_chars, trace_state, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                (run_id, seq_no, request_id, weak_model_id, strong_model_id, task_sha256, task_chars,
                 "open", self._clock()),
            )

    def append_event(self, run_id: str, kind: str, payload: dict[str, Any], *,
                     call_id: str | None = None, model_id: str | None = None) -> int:
        with self._lock, self._conn:
            self._require_open(run_id)
            seq = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id = ?", (run_id,)
            ).fetchone()[0]
            self._conn.execute(
                "INSERT INTO events(run_id, seq, kind, ts, call_id, model_id, payload) VALUES (?,?,?,?,?,?,?)",
                (run_id, seq, kind, self._clock(), call_id, model_id,
                 json.dumps(redact(payload), sort_keys=True, separators=(",", ":"))),
            )
            return seq

    def record_call(self, run_id: str, call: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._require_open(run_id)
            self._conn.execute(
                "INSERT INTO calls(run_id, call_id, ordinal, model_id, tier, outcome, estimated_cost, "
                "provider_cost, cost_source, input_tokens, output_tokens, duration_ms, error_type) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, call["call_id"], call["ordinal"], call["model_id"], call["tier"], call["outcome"],
                 call.get("estimated_cost"), call.get("provider_cost"), call.get("cost_source"),
                 call.get("input_tokens"), call.get("output_tokens"), call.get("duration_ms"),
                 call.get("error_type")),
            )

    def finish_run(self, run_id: str, summary: dict[str, Any]) -> None:
        with self._lock, self._conn:
            self._require_open(run_id)
            self._conn.execute(
                "UPDATE runs SET trace_state='complete', finished_at=?, status=?, reason=?, final_answer=?, "
                "total_cost=?, estimated_total_cost=?, elapsed_ms=?, attempted_calls=?, answered_calls=?, "
                "retry_count=?, escalation_count=?, input_tokens=?, output_tokens=? WHERE run_id=?",
                (self._clock(), summary["status"], redact(summary["reason"]),
                 redact(summary.get("final_answer")), summary.get("total_cost"),
                 summary.get("estimated_total_cost"), summary["elapsed_ms"], summary["attempted_calls"],
                 summary["answered_calls"], summary["retry_count"], summary["escalation_count"],
                 summary.get("input_tokens"), summary.get("output_tokens"), run_id),
            )
            seq = self._conn.execute(
                "SELECT COALESCE(MAX(seq), 0) + 1 FROM events WHERE run_id = ?", (run_id,)
            ).fetchone()[0]
            self._conn.execute(
                "INSERT INTO events(run_id, seq, kind, ts, call_id, model_id, payload) VALUES (?,?,?,?,?,?,?)",
                (run_id, seq, "run_finished", self._clock(), None, None,
                 json.dumps({"status": summary["status"]}, sort_keys=True)),
            )

    def count_discarded_event(self, run_id: str) -> None:
        """Count a late event that arrived after its run was finalized."""
        with self._lock, self._conn:
            self._conn.execute(
                "UPDATE runs SET late_events_discarded = late_events_discarded + 1 WHERE run_id = ?", (run_id,)
            )

    def recover_interrupted(self) -> int:
        """Mark runs still open as interrupted. Call only when no recorder is live."""
        with self._lock, self._conn:
            cursor = self._conn.execute(
                "UPDATE runs SET trace_state='interrupted', finished_at=? WHERE trace_state='open'",
                (self._clock(),),
            )
            return cursor.rowcount

    # -- reads ------------------------------------------------------------------

    def run(self, run_id: str) -> dict[str, Any] | None:
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,))
            row = cursor.fetchone()
            if row is None:
                return None
            return dict(zip([c[0] for c in cursor.description], row, strict=True))

    def runs(self) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM runs ORDER BY seq_no")
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def events(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self._conn.execute(
                "SELECT seq, kind, ts, call_id, model_id, payload FROM events WHERE run_id=? ORDER BY seq",
                (run_id,),
            )
            return [
                {"seq": seq, "kind": kind, "ts": ts, "call_id": call_id, "model_id": model_id,
                 "payload": json.loads(payload)}
                for seq, kind, ts, call_id, model_id, payload in cursor.fetchall()
            ]

    def calls(self, run_id: str) -> list[dict[str, Any]]:
        with self._lock:
            cursor = self._conn.execute("SELECT * FROM calls WHERE run_id=? ORDER BY ordinal", (run_id,))
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]

    def verify_trace(self, run_id: str) -> list[str]:
        """Return integrity problems for one run; an empty list means the trace is consistent."""
        problems: list[str] = []
        run = self.run(run_id)
        if run is None:
            return [f"run {run_id} does not exist"]
        events = self.events(run_id)
        seqs = [event["seq"] for event in events]
        if seqs != list(range(1, len(seqs) + 1)):
            problems.append("event sequence is not contiguous from 1")
        started_calls = [e["call_id"] for e in events if e["kind"] == "call_started"]
        stored_calls = [c["call_id"] for c in self.calls(run_id)]
        if sorted(started_calls) != sorted(stored_calls):
            problems.append("stored call records do not match call_started events")
        if run["trace_state"] == "complete":
            if not events or events[-1]["kind"] != "run_finished":
                problems.append("complete run has no final run_finished event")
        elif run["trace_state"] == "open":
            problems.append("run is still open")
        elif run["trace_state"] == "interrupted":
            problems.append("run was interrupted before finalization")
        return problems

    def export_jsonl(self, target: TextIO | str | Path) -> int:
        """Write all runs, calls and events as JSON Lines. Returns the number of lines.

        Output order and key order are deterministic, so exporting the same
        store twice produces identical bytes.
        """
        lines = []
        for run in self.runs():
            run_out = {k: run[k] for k in sorted(run)}
            lines.append({"type": "run", **run_out})
            for call in self.calls(run["run_id"]):
                lines.append({"type": "call", "run_id": run["run_id"], **{k: call[k] for k in sorted(call)}})
            for event in self.events(run["run_id"]):
                lines.append({"type": "event", "run_id": run["run_id"], **event})
        text = "".join(json.dumps(line, sort_keys=True, ensure_ascii=False) + "\n" for line in lines)
        if isinstance(target, (str, Path)):
            Path(target).write_text(text, encoding="utf-8", newline="\n")
        else:
            target.write(text)
        return len(lines)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def __enter__(self) -> "SqliteRunStore":
        return self

    def __exit__(self, *_exc: object) -> None:
        # Close even when the block raised: an open connection keeps the database
        # file locked on Windows and leaks a ResourceWarning everywhere.
        self.close()

    def _require_open(self, run_id: str) -> None:
        row = self._conn.execute("SELECT trace_state FROM runs WHERE run_id=?", (run_id,)).fetchone()
        if row is None:
            raise TraceStoreError(f"unknown run {run_id}")
        if row[0] != "open":
            raise TraceStoreError(f"run {run_id} is {row[0]}; events cannot be appended")
