"""Equal-budget comparison of retrieval strategies over synthetic multi-session fixtures.

Both strategies read the same governed store, with the same scopes, TTLs,
supersessions and deletions. Only the ranking differs. The sessions are generated
from a seed. They are synthetic, and they test the mechanics of the memory. They
are NOT evidence about real user sessions, and no winner is claimed.

Reported per strategy:
- Recall@k, the fraction of each query's relevant active entries found in the top k,
  averaged over answerable queries;
- latency, measured separately, because it depends on the machine.

Reported for the store:
- content bytes and embedding bytes, both deterministic;
- embedding tokens: not measured. No tokenizer and no provider are used.
"""
from __future__ import annotations

import math
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from .interface import MemoryConflictError, MemoryEntry, MemoryScopeError
from .strategies import DenseRetriever, LexicalRetriever

TOPICS = ("billing", "search", "routing", "memory", "deploy", "audit")
ATTRIBUTES = ("owner", "status", "limit")
SCOPES = ("project-a", "project-b")
EMBEDDING_DIM = len(TOPICS)


@dataclass(frozen=True)
class Query:
    scope: str
    topic: str
    attribute: str
    text: str
    embedding: tuple[float, ...]
    relevant_keys: frozenset[str]
    now: float


@dataclass
class Scenario:
    seed: int
    store_operations: list[Callable] = field(default_factory=list)
    queries: list[Query] = field(default_factory=list)
    expected_conflicts: int = 0
    expected_scope_refusals: int = 0
    now: float = 0.0


def _topic_vector(topic: str, rng: random.Random) -> tuple[float, ...]:
    base = [0.0] * EMBEDDING_DIM
    base[TOPICS.index(topic)] = 1.0
    return tuple(x + rng.uniform(-0.05, 0.05) for x in base)


def build_scenario(seed: int) -> Scenario:
    """Deterministic synthetic sessions. Four sessions, two scopes, conflicts, supersession,
    a cross-scope supersession attempt, soft deletions and a stale TTL entry."""
    rng = random.Random(seed)
    scenario = Scenario(seed=seed, now=20.0)
    ops: list[Callable] = []

    def write(entry: MemoryEntry):
        # Errors propagate to evaluate_strategies, which counts them. Nothing is swallowed here.
        ops.append(lambda store: store.put(entry))

    # Session 1: base facts in both scopes. 'status' facts expire after 5 time units.
    for scope in SCOPES:
        for topic in TOPICS:
            for attribute in ATTRIBUTES:
                key = f"{topic}.{attribute}"
                write(MemoryEntry(
                    scope=scope, key=key, value=f"{topic} {attribute} is {scope} {topic} {attribute} v1",
                    source_ref="session://s1/turn-1", timestamp=1.0, confidence=0.9,
                    freshness_seconds=5.0 if attribute == "status" else None,
                    embedding=_topic_vector(topic, rng),
                ))
    # A key that exists only in project-a, used as the target of a cross-scope takeover attempt.
    for topic in TOPICS:
        write(MemoryEntry(
            scope="project-a", key=f"{topic}.budget", value=f"{topic} budget is project-a only",
            source_ref="session://s1/turn-2", timestamp=1.0, confidence=0.9, embedding=_topic_vector(topic, rng),
        ))
    # Session 2: conflicting overwrite refused; 'owner' updated by supersession.
    for scope in SCOPES:
        for topic in TOPICS:
            write(MemoryEntry(
                scope=scope, key=f"{topic}.owner", value="overwrite attempt", source_ref="session://s2/turn-1",
                timestamp=10.0, confidence=0.5, embedding=_topic_vector(topic, rng),
            ))
            scenario.expected_conflicts += 1
            write(MemoryEntry(
                scope=scope, key=f"{topic}.owner@v2", value=f"{topic} owner is {scope} {topic} owner v2",
                source_ref="session://s2/turn-2", timestamp=10.0, confidence=0.95,
                embedding=_topic_vector(topic, rng), supersedes=f"{topic}.owner",
            ))
    # Session 3: a cross-scope supersession attempt is refused; 'limit' is soft-deleted for one topic.
    for topic in TOPICS:
        write(MemoryEntry(
            scope="project-b", key=f"{topic}.budget@takeover", value="cross scope takeover",
            source_ref="session://s3/turn-1", timestamp=15.0, confidence=0.99,
            embedding=_topic_vector(topic, rng), supersedes=f"{topic}.budget",
        ))
        scenario.expected_scope_refusals += 1
    ops.append(lambda store: store.delete("project-a", f"{TOPICS[0]}.limit"))
    scenario.store_operations = ops

    # Queries: current, answerable facts only. 'status' is stale by now=20, so it is unanswerable.
    for scope in SCOPES:
        for topic in TOPICS:
            for attribute in ATTRIBUTES:
                if attribute == "status":
                    relevant = frozenset()
                elif attribute == "owner":
                    relevant = frozenset({f"{topic}.owner@v2"})
                elif scope == "project-a" and topic == TOPICS[0]:
                    relevant = frozenset()  # soft-deleted
                else:
                    relevant = frozenset({f"{topic}.{attribute}"})
                scenario.queries.append(Query(
                    scope=scope, topic=topic, attribute=attribute,
                    text=f"what is the current {attribute} of {topic}",
                    embedding=_topic_vector(topic, rng), relevant_keys=relevant, now=scenario.now,
                ))
    return scenario


def _recall(hits, relevant: frozenset[str]) -> float:
    found = sum(1 for hit in hits if hit.entry.key in relevant)
    return found / len(relevant)


def evaluate_strategies(scenario: Scenario, store, ks=(1, 2, 3)) -> dict:
    """Apply the scenario to a store and score both strategies on identical state."""
    conflicts = 0
    refusals = 0
    for operation in scenario.store_operations:
        try:
            operation(store)
        except MemoryConflictError:
            conflicts += 1
        except MemoryScopeError:
            refusals += 1
    if conflicts != scenario.expected_conflicts or refusals != scenario.expected_scope_refusals:
        raise AssertionError("the store did not refuse the expected conflicting or cross-scope writes")

    strategies = {"lexical_reference": LexicalRetriever(store), "dense_cosine": DenseRetriever(store)}
    answerable = [q for q in scenario.queries if q.relevant_keys]
    results = {}
    for name, retriever in strategies.items():
        recalls = {k: [] for k in ks}
        for query in answerable:
            for k in ks:
                if name == "lexical_reference":
                    hits = retriever.retrieve(query.scope, query.text, k=k, now=query.now)
                else:
                    hits = retriever.retrieve(query.scope, query.embedding, k=k, now=query.now)
                recalls[k].append(_recall(hits, query.relevant_keys))
        results[name] = {
            "recall_at_k": {str(k): math.fsum(values) / len(values) for k, values in recalls.items()},
            "answerable_queries": len(answerable),
            "unanswerable_queries": len(scenario.queries) - len(answerable),
        }
    return results


def measure_latency(scenario: Scenario, store, repeats: int = 3, k: int = 2) -> dict:
    """Wall-clock latency per query. Machine-dependent: keep it out of deterministic reports."""
    strategies = {"lexical_reference": LexicalRetriever(store), "dense_cosine": DenseRetriever(store)}
    timings = {}
    for name, retriever in strategies.items():
        samples = []
        for _ in range(repeats):
            for query in scenario.queries:
                started = time.perf_counter()
                if name == "lexical_reference":
                    retriever.retrieve(query.scope, query.text, k=k, now=query.now)
                else:
                    retriever.retrieve(query.scope, query.embedding, k=k, now=query.now)
                samples.append((time.perf_counter() - started) * 1000)
        samples.sort()
        p95 = samples[min(len(samples) - 1, math.ceil(0.95 * len(samples)) - 1)]
        timings[name] = {"mean_ms": math.fsum(samples) / len(samples), "p95_ms": p95, "samples": len(samples)}
    return timings


def run_comparison(seed: int, database: str | Path) -> tuple[dict, dict]:
    """Return (deterministic_report, latency_report) for one seed on a fresh database."""
    from .ekv import SQLiteEkvMemory

    path = Path(database)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    store = SQLiteEkvMemory(str(path))
    try:
        scenario = build_scenario(seed)
        quality = evaluate_strategies(scenario, store)
        storage = store.storage_bytes()
        file_bytes = path.stat().st_size
        total = storage["content_bytes"] + storage["embedding_bytes"]
        report = {
            "evidence_scope": "synthetic_fixtures_only",
            "seed": seed,
            "sessions": 4,
            "scopes": list(SCOPES),
            "queries": len(scenario.queries),
            "strategies": quality,
            "conflicts_refused": scenario.expected_conflicts,
            "cross_scope_refusals": scenario.expected_scope_refusals,
            "storage": {
                "content_bytes": storage["content_bytes"],
                "embedding_bytes": storage["embedding_bytes"],
                "embedding_share": storage["embedding_bytes"] / total if total else 0.0,
                "database_file_bytes": file_bytes,
            },
            "embedding_tokens": None,
            "embedding_tokens_reason": "not measured: no tokenizer or provider is used",
            "baseline_comparison": "both strategies run on the same governed store; no external baseline exists",
            "claims": "mechanics only; no strategy is recommended and no migration is implied",
        }
        latency = measure_latency(scenario, store)
        return report, {"evidence_scope": "synthetic_fixtures_only", "seed": seed,
                        "machine_dependent": True, "strategies": latency}
    finally:
        store.close()
