import sqlite3
import unittest

from memory import MemoryEntry, SQLiteEkvMemory


class EkvMemoryTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteEkvMemory()
        self.addCleanup(self.store.close)

    def entry(self, key, value, **kwargs):
        fields = dict(source_ref="session://fixture/1", scope="project", timestamp=100.0,
                      confidence=0.9, embedding=(1.0, 0.0))
        fields.update(kwargs)
        return MemoryEntry(key, value, **fields)

    def test_exact_key_and_provenance(self):
        self.store.put(self.entry("decision", "use sqlite"))
        found = self.store.get("decision", now=101)
        self.assertEqual(found.value, "use sqlite")
        self.assertEqual(found.source_ref, "session://fixture/1")

    def test_dense_retrieval_respects_scope_and_similarity(self):
        self.store.put(self.entry("a", "alpha", embedding=(1.0, 0.0)))
        self.store.put(self.entry("b", "beta", embedding=(0.0, 1.0)))
        self.store.put(self.entry("other", "private scope", scope="other", embedding=(1.0, 0.0)))
        self.assertEqual([x.key for x in self.store.retrieve_dense((0.9, 0.1), scope="project")], ["a", "b"])

    def test_stale_entries_are_not_retrieved(self):
        self.store.put(self.entry("old", "old value", timestamp=10, freshness_seconds=5))
        self.assertIsNone(self.store.get("old", now=16))
        self.assertEqual(self.store.retrieve_dense((1, 0), scope="project", now=16), [])

    def test_conflicting_key_is_rejected_without_overwrite(self):
        self.store.put(self.entry("decision", "original"))
        with self.assertRaises(sqlite3.IntegrityError):
            self.store.put(self.entry("decision", "conflicting"))
        self.assertEqual(self.store.get("decision", now=101).value, "original")

    def test_supersession_hides_old_and_keeps_history(self):
        self.store.put(self.entry("v1", "old"))
        self.store.put(self.entry("v2", "new", supersedes_key="v1"))
        self.assertIsNone(self.store.get("v1", now=101))
        self.assertEqual(self.store.get("v2", now=101).value, "new")
        self.assertEqual(self.store.get("v1", include_inactive=True).value, "old")

    def test_deletion_is_soft_and_idempotent(self):
        self.store.put(self.entry("x", "value"))
        self.assertTrue(self.store.delete("x"))
        self.assertFalse(self.store.delete("x"))
        self.assertIsNone(self.store.get("x"))
        self.assertEqual(self.store.get("x", include_inactive=True).value, "value")

    def test_invalid_confidence_rejected(self):
        with self.assertRaises(ValueError):
            self.store.put(self.entry("bad", "value", confidence=1.5))


if __name__ == "__main__":
    unittest.main()
