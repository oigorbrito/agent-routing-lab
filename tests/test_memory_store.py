"""Governed memory store: provenance, scope, conflicts, supersession, TTL and soft deletion."""
import unittest

from memory import (
    MemoryConflictError, MemoryEntry, MemoryScopeError, MemoryValidationError, SQLiteEkvMemory,
)


def entry(key="decision", value="use sqlite", scope="project", **kwargs):
    fields = dict(source_ref="session://s1/turn-1", timestamp=100.0, confidence=0.9, embedding=(1.0, 0.0))
    fields.update(kwargs)
    return MemoryEntry(scope=scope, key=key, value=value, **fields)


class StoreSemanticsTests(unittest.TestCase):
    def setUp(self):
        self.store = SQLiteEkvMemory()
        self.addCleanup(self.store.close)

    def test_exact_lookup_returns_full_provenance(self):
        self.store.put(entry())
        found = self.store.get("project", "decision", now=101)
        self.assertEqual((found.value, found.source_ref, found.confidence, found.timestamp),
                         ("use sqlite", "session://s1/turn-1", 0.9, 100.0))

    def test_provenance_and_scope_are_mandatory(self):
        for field in ("source_ref", "scope", "value", "key"):
            with self.subTest(field=field):
                with self.assertRaises(MemoryValidationError):
                    entry(**{field: "   "})

    def test_invalid_numbers_are_refused(self):
        for overrides in ({"confidence": 1.5}, {"confidence": True}, {"timestamp": float("nan")},
                          {"freshness_seconds": -1.0}, {"embedding": (float("inf"),)}, {"supersedes": "decision"}):
            with self.subTest(overrides=overrides):
                with self.assertRaises(MemoryValidationError):
                    entry(**overrides)

    def test_same_key_in_one_scope_is_a_conflict_and_nothing_is_overwritten(self):
        self.store.put(entry(value="original"))
        with self.assertRaises(MemoryConflictError):
            self.store.put(entry(value="conflicting"))
        self.assertEqual(self.store.get("project", "decision", now=101).value, "original")

    def test_same_key_in_two_scopes_do_not_interact(self):
        self.store.put(entry(scope="project-a", value="a"))
        self.store.put(entry(scope="project-b", value="b"))
        self.assertEqual(self.store.get("project-a", "decision", now=101).value, "a")
        self.assertEqual(self.store.get("project-b", "decision", now=101).value, "b")

    def test_lookup_never_crosses_scopes(self):
        self.store.put(entry(scope="project-a"))
        self.assertIsNone(self.store.get("project-b", "decision", now=101))
        self.assertEqual(self.store.active_entries("project-b", now=101), [])

    def test_supersession_hides_the_old_entry_and_keeps_the_audit_trail(self):
        self.store.put(entry(key="v1", value="old"))
        self.store.put(entry(key="v2", value="new", supersedes="v1"))
        self.assertIsNone(self.store.get("project", "v1", now=101))
        self.assertEqual(self.store.get("project", "v2", now=101).value, "new")
        kept = self.store.get("project", "v1", now=101, include_inactive=True)
        self.assertEqual(kept.value, "old")
        self.assertEqual(kept.key, "v1")

    def test_supersession_cannot_cross_scopes(self):
        self.store.put(entry(key="secret", scope="project-a"))
        with self.assertRaises(MemoryScopeError):
            self.store.put(entry(key="takeover", scope="project-b", supersedes="secret"))
        self.assertEqual(self.store.get("project-a", "secret", now=101).value, "use sqlite")
        self.assertIsNone(self.store.get("project-b", "takeover", now=101))

    def test_superseding_an_inactive_entry_is_refused(self):
        self.store.put(entry(key="v1"))
        self.store.put(entry(key="v2", supersedes="v1"))
        with self.assertRaises(MemoryScopeError):
            self.store.put(entry(key="v3", supersedes="v1"))

    def test_superseding_a_missing_key_is_refused(self):
        with self.assertRaises(MemoryScopeError):
            self.store.put(entry(key="v2", supersedes="ghost"))

    def test_ttl_excludes_stale_entries_from_lookup_without_deleting_them(self):
        self.store.put(entry(key="old", timestamp=10.0, freshness_seconds=5.0))
        self.assertIsNotNone(self.store.get("project", "old", now=15.0))
        self.assertIsNone(self.store.get("project", "old", now=15.5))
        self.assertEqual(self.store.active_entries("project", now=15.5), [])
        self.assertIsNotNone(self.store.get("project", "old", now=15.5, include_inactive=True))

    def test_deletion_is_soft_and_idempotent(self):
        self.store.put(entry(key="x"))
        self.assertTrue(self.store.delete("project", "x"))
        self.assertFalse(self.store.delete("project", "x"))
        self.assertIsNone(self.store.get("project", "x", now=101))
        self.assertEqual(self.store.get("project", "x", now=101, include_inactive=True).value, "use sqlite")

    def test_deleting_in_another_scope_changes_nothing(self):
        self.store.put(entry(key="x", scope="project-a"))
        self.assertFalse(self.store.delete("project-b", "x"))
        self.assertIsNotNone(self.store.get("project-a", "x", now=101))

    def test_history_includes_inactive_records_for_audit(self):
        self.store.put(entry(key="v1"))
        self.store.put(entry(key="v2", supersedes="v1"))
        self.store.delete("project", "v2")
        self.assertEqual([e.key for e in self.store.history("project")], ["v1", "v2"])

    def test_storage_accounting_separates_content_from_embeddings(self):
        self.store.put(entry(key="a", value="abc", embedding=(1.0, 0.0)))
        counts = self.store.storage_bytes()
        self.assertGreater(counts["content_bytes"], 0)
        self.assertGreater(counts["embedding_bytes"], 0)
        with SQLiteEkvMemory() as empty:
            self.assertEqual(empty.storage_bytes(), {"content_bytes": 0, "embedding_bytes": 0})


if __name__ == "__main__":
    unittest.main()
