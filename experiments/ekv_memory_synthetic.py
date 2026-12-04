"""Offline synthetic retrieval comparison; no external embeddings or private data."""
from __future__ import annotations

import json
from memory import MemoryEntry, SQLiteEkvMemory


SESSIONS = (
    ("s1", "remember project uses sqlite", (1.0, 0.0)),
    ("s2", "routing cascade requires verifier", (0.0, 1.0)),
    ("s3", "sqlite memory keeps provenance", (0.9, 0.1)),
)


def main():
    store = SQLiteEkvMemory()
    try:
        for index, (session, value, vector) in enumerate(SESSIONS):
            store.put(MemoryEntry(
                key=f"fixture:{index}", value=value, source_ref=f"synthetic://{session}",
                scope="fixture", timestamp=100.0 + index, confidence=1.0, embedding=vector,
            ))
        queries = ((1.0, 0.0, "fixture:0"), (0.0, 1.0, "fixture:1"))
        rows = []
        for query, expected in ((q, key) for qx, qy, key in queries for q in [(qx, qy)]):
            retrieved = store.retrieve_dense(query, scope="fixture", k=2, now=200.0)
            rows.append({"expected": expected, "retrieved": [item.key for item in retrieved],
                         "hit_at_2": expected in [item.key for item in retrieved]})
        report = {
            "evidence_scope": "synthetic_fixtures_only",
            "queries": len(rows),
            "recall_at_2": sum(row["hit_at_2"] for row in rows) / len(rows),
            "stored_entries": len(SESSIONS),
            "storage_bytes": store._db.execute("SELECT SUM(LENGTH(key)+LENGTH(value)+LENGTH(source_ref)+LENGTH(embedding)) FROM memory").fetchone()[0],
            "embedding_token_cost": "not_measured_fixture_vectors_only",
            "baseline_comparison": "not_claimed_no_existing_equivalent_baseline",
        }
        print(json.dumps(report, indent=2, sort_keys=True))
    finally:
        store.close()


if __name__ == "__main__":
    main()
