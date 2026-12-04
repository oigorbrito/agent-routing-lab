# External governed memory (EKV): interface, semantics and evaluation

**Status:** implemented as an opt-in, replaceable module (`memory/`). **It is not used by the runtime, the harness or the examples by default, and it has not been migrated to anything.** A migration needs evidence from a controlled comparison on realistic sessions, which this repository does not contain.

## Layers

| Layer | Module | Responsibility |
|---|---|---|
| Interface | `memory/interface.py` | `MemoryEntry`, `Hit`, the `MemoryStore` protocol, the error types, deterministic ranking. |
| Governed store | `memory/ekv.py` | `SQLiteEkvMemory`. Persistence, provenance, scope, conflicts, supersession, TTL, soft deletion. Standard library only. |
| Retrieval | `memory/strategies.py` | `LexicalRetriever` (reference) and `DenseRetriever` (cosine). They rank only active entries in their scope. |
| Evaluation | `memory/evaluation.py` | Seeded synthetic sessions, equal-budget comparison, Recall@k, storage accounting, latency. |

A retrieval strategy never sees the storage format. A store never sees the ranking method. Either can be replaced.

## Entry contract

`MemoryEntry(scope, key, value, source_ref, timestamp, confidence, freshness_seconds=None, embedding=None, supersedes=None)`

- `scope`, `key`, `value` and `source_ref` must be non-empty. **Provenance is mandatory.**
- `confidence` is a finite number in `[0, 1]`. It is a stored attribute used as a tie-breaker. It is not a calibrated probability.
- `timestamp` is finite. `freshness_seconds`, if set, is a TTL from the timestamp.
- `embedding` is caller-supplied and optional. The module never calls an embedding provider.

## Semantics

| Situation | Behaviour |
|---|---|
| Same key written twice in one scope | **Refused** (`MemoryConflictError`). Nothing is overwritten. |
| Same key in two scopes | Independent. No interaction. |
| Update | Write a new key with `supersedes=<old key>`. The old entry is kept, with a pointer to its successor. |
| Supersession of a missing, inactive or deleted entry, or across scopes | **Refused** (`MemoryScopeError`). |
| Lookup or retrieval in another scope | Never returns entries from the requested scope only. |
| TTL expired | Excluded from lookup and retrieval. Not deleted. Visible with `include_inactive=True`. |
| Deletion | Soft and idempotent. A second delete returns `False`. |
| Audit | `history(scope)` returns every record, including inactive ones. |
| Reopened file database | Every guarantee above holds across connections and processes. |
| Incompatible schema version | Refused. Not migrated silently. |

## Ranking

Both strategies sort by score, then confidence, then timestamp, then scope and key. The order is fully determined by the data.

- **Lexical (reference):** score = fraction of query words found in the entry value. Words are lowercase `[a-z0-9]+`.
- **Dense:** score = cosine similarity. Entries with a different dimension, no embedding, or a zero vector are skipped.

## Evaluation

`run_comparison(seed, path)` builds a seeded synthetic scenario and applies it to a fresh SQLite file:

- four sessions; two scopes; six topics; three attributes per topic;
- 12 conflicting overwrites, all refused;
- 6 cross-scope supersession attempts, all refused;
- one soft deletion, and twelve `status` facts that expire by TTL before the queries;
- 36 queries, of which 23 have a relevant active answer and 13 do not.

Both strategies run on the **same store state**, with the same `k`.

| Metric | How it is computed | Deterministic? |
|---|---|---|
| Recall@k | Relevant active keys found in the top k, divided by the number of relevant keys, averaged over answerable queries. | Yes |
| Storage | UTF-8 bytes of content and of embeddings, and the database file size. | Yes |
| Embedding share | Embedding bytes divided by total stored bytes. | Yes |
| Embedding tokens | **Not measured.** No tokenizer and no provider are used, so the field is `null`. | — |
| Latency | Wall-clock time per query, with the mean and p95 over repeats. | **No.** Reported in a separate object and flagged as machine-dependent. |

Run it with:

```
python experiments/ekv_memory_synthetic.py            # deterministic report
python experiments/ekv_memory_synthetic.py --latency  # plus machine-dependent latency
```

### Results on the synthetic fixture (seed 7)

The lexical reference reaches Recall@1 = Recall@2 = Recall@3 = 1.0. The dense strategy reaches Recall@3 = 1.0 and Recall@1 ≈ 0.52.

**These numbers describe the fixture, not the methods.** The fixture's embeddings encode only the topic, not the attribute, so dense retrieval cannot separate the three attributes of a topic, and the lexical strategy wins by construction. A real embedding model would behave differently. No strategy is recommended, and no migration is implied.

## What is not proven

- Behaviour on real user sessions, with real or paraphrased queries.
- Behaviour with real embedding models. The fixture vectors are not produced by any model.
- Embedding token cost, which is not measured.
- Latency on any particular machine, which is machine-dependent and is not compared across machines.
- Any advantage over a baseline that exists in the repository. **No memory baseline existed in this repository before this work.** The lexical reference was built here, over the same store, so the comparison is fair in governance but not an external benchmark.
- Semantic correctness of values. The store records what it was given, with its provenance. It does not check that a fact is true.
- Concurrent writers across processes. SQLite serialises writes, but this has not been stress-tested.

## Relation to PR #43

This module replaces the prototype proposed in PR #43. The changes are deliberate:

- keys are unique **per scope** rather than globally;
- supersession is checked against the same scope and against active entries;
- conflicts raise a typed error instead of a raw SQLite integrity error;
- `get` requires a scope;
- supersession is recorded as a pointer from the old entry to its successor, not as a boolean.

The prototype's tests were replaced by tests that cover these semantics, including persistence across connections.
