"""CLI input tests for the offline Phase 3 evaluator."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmark.run_records import RunRecordError
from scripts.evaluate_phase3 import load_run_records, main


class Phase3CliTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_loads_jsonl_records(self):
        path = self.root / "runs.jsonl"
        records = [
            {"query_id": "a" * 64, "status": "completed"},
            {"query_id": "b" * 64, "status": "completed"},
        ]
        path.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
        self.assertEqual(load_run_records(path), records)

    def test_rejects_malformed_jsonl(self):
        path = self.root / "runs.jsonl"
        path.write_text('{"query_id":\n', encoding="utf-8")
        with self.assertRaisesRegex(RunRecordError, "line 1 is invalid"):
            load_run_records(path)

    def test_rejects_non_object_jsonl_record(self):
        path = self.root / "runs.jsonl"
        path.write_text('[]\n', encoding="utf-8")
        with self.assertRaisesRegex(RunRecordError, "must be an object"):
            load_run_records(path)

    def test_rejects_empty_jsonl(self):
        path = self.root / "runs.jsonl"
        path.write_text("\n  \n", encoding="utf-8")
        with self.assertRaisesRegex(RunRecordError, "contains no records"):
            load_run_records(path)

    def test_rejects_symlink_input(self):
        target = self.root / "target.jsonl"
        target.write_text("{}\n", encoding="utf-8")
        link = self.root / "link.jsonl"
        try:
            link.symlink_to(target)
        except (OSError, NotImplementedError):
            self.skipTest("symlinks are unavailable on this platform")
        with self.assertRaisesRegex(RunRecordError, "non-symlink"):
            load_run_records(link)

    def test_cli_requires_explicit_held_out_confirmation(self):
        args = [
            "--artifacts-dir", str(self.root),
            "--test-manifest", str(self.root / "manifest.json"),
            "--run-records", str(self.root / "runs.jsonl"),
        ]
        with self.assertRaises(SystemExit) as raised:
            main(args)
        self.assertEqual(raised.exception.code, 2)

    def test_cli_emits_evaluator_result(self):
        records = self.root / "runs.jsonl"
        records.write_text(json.dumps({"query_id": "a" * 64}) + "\n", encoding="utf-8")
        args = [
            "--artifacts-dir", str(self.root),
            "--test-manifest", str(self.root / "manifest.json"),
            "--run-records", str(records),
            "--confirm-held-out-evaluation",
        ]
        output = io.StringIO()
        with patch("scripts.evaluate_phase3.evaluate_held_out",
                   return_value={"status": "evaluated", "rows": 1}), contextlib.redirect_stdout(output):
            self.assertEqual(main(args), 0)
        self.assertEqual(json.loads(output.getvalue()), {"status": "evaluated", "rows": 1})


if __name__ == "__main__":
    unittest.main()
