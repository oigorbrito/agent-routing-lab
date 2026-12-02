from __future__ import annotations

import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.provision_frugalgpt_artifact import validate_member_names, provision, EXPECTED_SIZE


class FrugalGPTProvisioningTests(unittest.TestCase):
    def test_finds_strategy_inside_upstream_archive_root(self):
        self.assertEqual(
            validate_member_names(["HEADLINES/cascade_strategy.json", "HEADLINES/model/a/config.json"]),
            "HEADLINES/cascade_strategy.json",
        )

    def test_rejects_path_traversal(self):
        with self.assertRaisesRegex(ValueError, "unsafe ZIP member"):
            validate_member_names(["../escape", "HEADLINES/cascade_strategy.json"])

    def test_rejects_ambiguous_or_missing_strategy(self):
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_member_names(["one/cascade_strategy.json", "two/cascade_strategy.json"])
        with self.assertRaisesRegex(ValueError, "exactly one"):
            validate_member_names(["HEADLINES/model/config.json"])

    def test_extracts_valid_archive_without_overwriting(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            archive_path = root / "fixture.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("HEADLINES/cascade_strategy.json", "{}")
                archive.writestr("HEADLINES/model/config.json", "{}")
            # The pinned upstream asset's published byte size is part of the
            # provisioning contract; pad this local fixture to exercise the
            # extraction path without downloading the 988 MB bundle.
            with archive_path.open("ab") as output:
                output.write(b" " * (EXPECTED_SIZE - archive_path.stat().st_size))
            artifact = provision(root / "out", archive_path)
            self.assertEqual(artifact, root / "out" / "HEADLINES")
            self.assertTrue((artifact / "cascade_strategy.json").is_file())
            with self.assertRaises(FileExistsError):
                provision(root / "out", archive_path)


if __name__ == "__main__":
    unittest.main()
