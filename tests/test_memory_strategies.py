"""Retrieval strategies: exact scores, deterministic ranking, scope and governance, and no hard coupling."""
import json
import math
import subprocess
import sys
import unittest
from fractions import Fraction
from pathlib import Path

from memory import DenseRetriever, LexicalRetriever, MemoryEntry, MemoryValidationError, SQLiteEkvMemory
from memory.interface import rank

ROOT = Path(__file__).resolve().parents[1]


def mem(key, value, *, scope="project", timestamp=1.0, confidence=0.9, embedding=None, **kwargs):
    return MemoryEntry(scope=scope, key=key, value=value, source_ref="session://s", timestamp=timestamp,
                       confidence=confidence, embedding=embedding, **kwargs)


class LexicalStrategyTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteEkvMemory()
        self.addCleanup(self.store.close)
        self.retriever = LexicalRetriever(self.store)

    def test_score_is_exact_word_coverage_of_the_query(self):
        self.store.put(mem("owner", "billing owner is ana"))
        hits = self.retriever.retrieve("project", "what is the current owner of billing", k=1, now=2.0)
        # Query words: what, is, the, current, owner, of, billing (7). Shared: is, owner, billing (3).
        self.assertEqual(Fraction(hits[0].score).limit_denominator(100), Fraction(3, 7))

    def test_empty_query_returns_nothing(self):
        self.store.put(mem("x", "anything at all"))
        self.assertEqual(self.retriever.retrieve("project", "!!! ???", k=3, now=2.0), [])

    def test_only_active_in_scope_entries_are_ranked(self):
        self.store.put(mem("a", "shared words here", scope="project-a"))
        self.store.put(mem("b", "shared words here", scope="project-b"))
        self.store.put(mem("c", "shared words here", freshness_seconds=1.0, timestamp=0.0))
        self.store.put(mem("d", "shared words here"))
        self.store.delete("project", "d")
        keys = [h.entry.key for h in self.retriever.retrieve("project", "shared words", k=5, now=2.0)]
        self.assertEqual(keys, [])  # c is stale at now=2.0; d is deleted; a and b are in other scopes

    def test_superseded_entries_are_not_ranked(self):
        self.store.put(mem("v1", "owner is ana"))
        self.store.put(mem("v2", "owner is bruno", supersedes="v1"))
        keys = [h.entry.key for h in self.retriever.retrieve("project", "owner", k=5, now=2.0)]
        self.assertEqual(keys, ["v2"])

    def test_k_must_be_a_positive_integer(self):
        for bad in (0, -1, True, 1.5):
            with self.subTest(k=bad):
                with self.assertRaises(MemoryValidationError):
                    self.retriever.retrieve("project", "owner", k=bad, now=2.0)


class DenseStrategyTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteEkvMemory()
        self.addCleanup(self.store.close)
        self.retriever = DenseRetriever(self.store)

    def test_cosine_scores_are_exact(self):
        self.store.put(mem("same", "a", embedding=(1.0, 0.0)))
        self.store.put(mem("orth", "b", embedding=(0.0, 1.0)))
        self.store.put(mem("diag", "c", embedding=(1.0, 1.0)))
        hits = self.retriever.retrieve("project", (1.0, 0.0), k=3, now=2.0)
        self.assertEqual([h.entry.key for h in hits], ["same", "diag", "orth"])
        self.assertAlmostEqual(hits[0].score, 1.0)
        self.assertAlmostEqual(hits[1].score, 1 / math.sqrt(2))
        self.assertAlmostEqual(hits[2].score, 0.0)

    def test_dimension_mismatch_and_missing_embeddings_are_skipped(self):
        self.store.put(mem("three", "a", embedding=(1.0, 0.0, 0.0)))
        self.store.put(mem("none", "b"))
        self.store.put(mem("ok", "c", embedding=(1.0, 0.0)))
        self.assertEqual([h.entry.key for h in self.retriever.retrieve("project", (1.0, 0.0), k=5, now=2.0)], ["ok"])

    def test_zero_vectors_are_skipped_rather_than_dividing_by_zero(self):
        self.store.put(mem("zero", "a", embedding=(0.0, 0.0)))
        self.assertEqual(self.retriever.retrieve("project", (1.0, 0.0), k=5, now=2.0), [])

    def test_stale_entries_are_not_ranked(self):
        self.store.put(mem("old", "a", timestamp=0.0, freshness_seconds=1.0, embedding=(1.0, 0.0)))
        self.assertEqual(self.retriever.retrieve("project", (1.0, 0.0), k=5, now=2.0), [])

    def test_query_vector_must_be_finite_and_non_empty(self):
        for bad in ((), (float("nan"), 0.0)):
            with self.subTest(vector=bad):
                with self.assertRaises(MemoryValidationError):
                    self.retriever.retrieve("project", bad, k=1, now=2.0)


class RankingTests(unittest.TestCase):
    def test_ties_break_on_confidence_then_recency_then_key(self):
        a = mem("b", "x", confidence=0.5, timestamp=1.0)
        b = mem("a", "x", confidence=0.9, timestamp=1.0)
        c = mem("c", "x", confidence=0.9, timestamp=2.0)
        order = [h.entry.key for h in rank([(1.0, a), (1.0, b), (1.0, c)], k=3)]
        self.assertEqual(order, ["c", "a", "b"])


class NoHardCouplingTests(unittest.TestCase):
    def test_runtime_and_engine_do_not_import_memory_by_default(self):
        code = ("import sys, harness.runtime, cascade.engine, cascade.strategies;"
                "sys.exit(1 if any(m == 'memory' or m.startswith('memory.') for m in sys.modules) else 0)")
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
