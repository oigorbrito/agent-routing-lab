# Provenance-aware external key-value memory

## Prototype

`memory.SQLiteEkvMemory` is a replaceable, standard-library SQLite implementation. It provides exact-key lookup, scope-filtered cosine retrieval over caller-supplied embeddings, provenance references, confidence, timestamps, freshness TTL, supersession, and soft deletion. Embedding generation is injected by the caller; the repository makes no paid or network embedding calls.

## Semantics

- Keys are unique; conflicting writes fail rather than silently overwrite.
- Every entry requires a non-empty source reference and scope.
- Expired entries are excluded from ordinary lookup and dense retrieval.
- Supersession marks the previous entry inactive while preserving its audit record.
- Deletion is soft and idempotent; inactive records can be inspected explicitly.
- Dense retrieval ignores vectors with a dimension mismatch and ranks by cosine similarity.

## Evaluation boundary

Tests use synthetic multi-session fixtures only. This is an interface and behavior prototype, not a production memory migration. A fair comparison with the repository's existing memory baseline must use the same sessions, retrieval budget, embedding model, and token accounting; report Recall@k, storage bytes, embedding/token overhead, and latency. No private user data or held-out benchmark data is included. Keep summaries as optional navigation aids until a controlled local evaluation demonstrates material benefit.
