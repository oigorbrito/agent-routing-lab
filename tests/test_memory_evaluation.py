"""Equal-budget memory evaluation: metric arithmetic, accounting, determinism and claim discipline."""
import json
import tempfile
import unittest
from pathlib import Path

from memory import MemoryConflictError, MemoryEntry, SQLiteEkvMemory
from memory.evaluation import _recall, build_scenario, run_comparison
from memory.strategies import tokens
from memory.interface import Hit


class RecallArithmeticTests(unittest.TestCase):
    def test_recall_is_the_fraction_of_relevant_keys_in_the_top_k(self):
        entry = lambda key: MemoryEntry(scope="p", key=key, value="v", source_ref="s", timestamp=1.0, confidence=0.5)
        hits = [Hit(entry("a"), 0.9), Hit(entry("x"), 0.8)]
        self.assertEqual(_recall(hits, frozenset({"a", "b"})), 0.5)
        self.assertEqual(_recall(hits, frozenset({"a"})), 1.0)
        self.assertEqual(_recall([], frozenset({"a"})), 0.0)

    def test_tokenizer_is_lowercase_alphanumeric_and_set_valued(self):
        self.assertEqual(tokens("Owner: Ana, owner!"), frozenset({"owner", "ana"}))


class ScenarioAccountingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.report, self.latency = run_comparison(7, Path(self.temp.name) / "mem.sqlite")

    def test_scenario_counts_are_exact(self):
        self.assertEqual(self.report["queries"], 36)
        self.assertEqual(self.report["conflicts_refused"], 12)      # 6 topics x 2 scopes
        self.assertEqual(self.report["cross_scope_refusals"], 6)    # 6 takeover attempts
        strategies = self.report["strategies"]
        for name in ("lexical_reference", "dense_cosine"):
            self.assertEqual(strategies[name]["answerable_queries"], 23)    # 36 - 13
            self.assertEqual(strategies[name]["unanswerable_queries"], 13)  # 12 expired status + 1 deleted

    def test_reference_strategy_recall_is_exact_on_this_fixture(self):
        recall = self.report["strategies"]["lexical_reference"]["recall_at_k"]
        self.assertEqual(recall, {"1": 1.0, "2": 1.0, "3": 1.0})

    def test_dense_recall_reaches_one_at_k_equal_to_the_attribute_count(self):
        # The topic-only embedding cannot separate attributes, so the three entries of one
        # topic are ranked together. The top three always contain the relevant one.
        self.assertEqual(self.report["strategies"]["dense_cosine"]["recall_at_k"]["3"], 1.0)
        self.assertLess(self.report["strategies"]["dense_cosine"]["recall_at_k"]["1"], 1.0)

    def test_embedding_tokens_are_declared_unmeasured_not_zero(self):
        self.assertIsNone(self.report["embedding_tokens"])
        self.assertIn("not measured", self.report["embedding_tokens_reason"])

    def test_storage_share_is_consistent_with_its_components(self):
        storage = self.report["storage"]
        total = storage["content_bytes"] + storage["embedding_bytes"]
        self.assertAlmostEqual(storage["embedding_share"], storage["embedding_bytes"] / total)
        self.assertGreater(storage["embedding_bytes"], 0)

    def test_latency_is_reported_separately_and_flagged_machine_dependent(self):
        self.assertNotIn("mean_ms", json.dumps(self.report))
        self.assertTrue(self.latency["machine_dependent"])
        for name in ("lexical_reference", "dense_cosine"):
            self.assertGreater(self.latency["strategies"][name]["samples"], 0)

    def test_report_states_it_claims_no_winner(self):
        self.assertIn("no strategy is recommended", self.report["claims"])
        self.assertEqual(self.report["evidence_scope"], "synthetic_fixtures_only")


class DeterminismTests(unittest.TestCase):
    def test_same_seed_gives_byte_identical_deterministic_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            first, _ = run_comparison(7, Path(tmp) / "one.sqlite")
            second, _ = run_comparison(7, Path(tmp) / "two.sqlite")
        self.assertEqual(json.dumps(first, sort_keys=True), json.dumps(second, sort_keys=True))

    def test_scenario_operations_are_seed_deterministic(self):
        a, b = build_scenario(3), build_scenario(3)
        self.assertEqual([q.embedding for q in a.queries], [q.embedding for q in b.queries])


class ScenarioRefusalTests(unittest.TestCase):
    def test_a_store_that_accepted_a_conflict_would_fail_the_scenario(self):
        from memory.evaluation import evaluate_strategies

        class PermissiveStore(SQLiteEkvMemory):
            def put(self, entry):
                # A broken store that ignores a conflicting write instead of refusing it.
                if self.get(entry.scope, entry.key, now=0.0, include_inactive=True) is not None:
                    return
                super().put(entry)

        store = PermissiveStore()
        self.addCleanup(store.close)
        with self.assertRaises(AssertionError):
            evaluate_strategies(build_scenario(7), store)


if __name__ == "__main__":
    unittest.main()
