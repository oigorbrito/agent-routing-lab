"""Memory must survive session boundaries: write in one connection, reopen, retrieve in another."""
import sqlite3
import tempfile
import unittest
from pathlib import Path

from memory import (
    LexicalRetriever, MemoryConflictError, MemoryEntry, MemoryScopeError, SQLiteEkvMemory,
)
from memory.ekv import MemoryStoreSchemaError


class CrossSessionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        # addCleanup runs last-in-first-out: connections registered later close before the directory is removed.
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / "memory.sqlite")

    def open(self):
        return SQLiteEkvMemory(self.path)

    def test_facts_written_in_session_one_are_retrieved_in_session_two(self):
        first = self.open()
        first.put(MemoryEntry(scope="project", key="db", value="project uses sqlite storage",
                              source_ref="session://s1", timestamp=1.0, confidence=0.9))
        first.close()
        second = self.open()
        self.addCleanup(second.close)
        hits = LexicalRetriever(second).retrieve("project", "which storage does the project use", k=1, now=2.0)
        self.assertEqual([h.entry.key for h in hits], ["db"])
        self.assertEqual(hits[0].entry.source_ref, "session://s1")

    def test_supersession_made_in_one_session_is_visible_in_the_next(self):
        first = self.open()
        first.put(MemoryEntry(scope="project", key="v1", value="owner is ana", source_ref="session://s1",
                              timestamp=1.0, confidence=0.9))
        first.close()
        second = self.open()
        second.put(MemoryEntry(scope="project", key="v2", value="owner is bruno", source_ref="session://s2",
                               timestamp=2.0, confidence=0.9, supersedes="v1"))
        second.close()
        third = self.open()
        self.addCleanup(third.close)
        self.assertEqual([e.key for e in third.active_entries("project", now=3.0)], ["v2"])
        self.assertIsNone(third.get("project", "v1", now=3.0))

    def test_conflicts_are_still_refused_after_reopening(self):
        first = self.open()
        first.put(MemoryEntry(scope="project", key="k", value="one", source_ref="s", timestamp=1.0, confidence=0.9))
        first.close()
        second = self.open()
        self.addCleanup(second.close)
        with self.assertRaises(MemoryConflictError):
            second.put(MemoryEntry(scope="project", key="k", value="two", source_ref="s", timestamp=2.0,
                                   confidence=0.9))
        self.assertEqual(second.get("project", "k", now=3.0).value, "one")

    def test_scope_isolation_holds_across_sessions(self):
        first = self.open()
        first.put(MemoryEntry(scope="project-a", key="secret", value="a private fact", source_ref="s",
                              timestamp=1.0, confidence=0.9))
        first.close()
        second = self.open()
        self.addCleanup(second.close)
        self.assertEqual(LexicalRetriever(second).retrieve("project-b", "private fact", k=3, now=2.0), [])
        with self.assertRaises(MemoryScopeError):
            second.put(MemoryEntry(scope="project-b", key="takeover", value="x", source_ref="s", timestamp=2.0,
                                   confidence=0.9, supersedes="secret"))

    def test_deletion_persists_across_sessions(self):
        first = self.open()
        first.put(MemoryEntry(scope="project", key="gone", value="soon removed", source_ref="s",
                              timestamp=1.0, confidence=0.9))
        self.assertTrue(first.delete("project", "gone"))
        first.close()
        second = self.open()
        self.addCleanup(second.close)
        self.assertIsNone(second.get("project", "gone", now=2.0))
        self.assertEqual(second.get("project", "gone", now=2.0, include_inactive=True).value, "soon removed")

    def test_ttl_expiry_applies_after_reopening(self):
        first = self.open()
        first.put(MemoryEntry(scope="project", key="short", value="short lived", source_ref="s",
                              timestamp=10.0, confidence=0.9, freshness_seconds=5.0))
        first.close()
        second = self.open()
        self.addCleanup(second.close)
        self.assertIsNotNone(second.get("project", "short", now=14.0))
        self.assertIsNone(second.get("project", "short", now=16.0))

    def test_incompatible_schema_version_is_refused_not_migrated(self):
        store = self.open()
        store.close()
        raw = sqlite3.connect(self.path)
        raw.execute("UPDATE memory_meta SET version = 1")
        raw.commit()
        raw.close()
        with self.assertRaises(MemoryStoreSchemaError):
            self.open()


if __name__ == "__main__":
    unittest.main()
