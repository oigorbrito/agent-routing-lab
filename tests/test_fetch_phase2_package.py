import hashlib
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import scripts.fetch_phase2_package as fetch_mod
from scripts.fetch_phase2_package import (
    PACKAGE_ZIP_NAME,
    PACKAGE_ZIP_SHA256,
    PRESERVED_ARTIFACT_NAME,
    FetchError,
    extract_package,
    fetch,
    select_artifact,
    unwrap_package,
    verify_package,
)


def make_zip(members):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as bundle:
        for name, payload in members.items():
            bundle.writestr(name, payload)
    return buffer.getvalue()


class FetchPhase2PackageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)

    def artifact(self, artifact_id, created, *, expired=False, size=10, name=PRESERVED_ARTIFACT_NAME):
        return {"id": artifact_id, "name": name, "created_at": created, "expired": expired, "size_in_bytes": size}

    def test_selects_newest_unexpired_preserved_copy_only(self):
        listing = {"artifacts": [
            self.artifact(1, "2026-12-01T00:00:00Z"),
            self.artifact(2, "2026-12-03T00:00:00Z", expired=True),
            self.artifact(3, "2026-12-02T00:00:00Z"),
            self.artifact(4, "2026-12-04T00:00:00Z", name="routerbench-phase2-native-smoke"),
            self.artifact(5, "2026-12-04T01:00:00Z", size=0),
        ]}
        self.assertEqual(select_artifact(listing)["id"], 3)

    def test_no_usable_copy_fails_closed(self):
        with self.assertRaisesRegex(FetchError, "no unexpired"):
            select_artifact({"artifacts": [self.artifact(1, "2026-12-01T00:00:00Z", expired=True)]})

    def test_unwraps_the_single_inner_package_zip(self):
        inner = make_zip({"provenance.json": b"{}"})
        outer = make_zip({PACKAGE_ZIP_NAME: inner})
        self.assertEqual(unwrap_package(outer), inner)

    def test_rejects_unexpected_wrapper_contents(self):
        with self.assertRaisesRegex(FetchError, "unexpected artifact contents"):
            unwrap_package(make_zip({"provenance.json": b"{}"}))

    def test_pinned_hash_is_checked_before_extraction(self):
        with self.assertRaisesRegex(FetchError, "does not match the pinned"):
            verify_package(b"not the frozen package")
        self.assertEqual(len(PACKAGE_ZIP_SHA256), 64)

    def test_extraction_rejects_path_traversal(self):
        evil = make_zip({"../escape.txt": b"x", "provenance.json": b"{}"})
        with self.assertRaisesRegex(FetchError, "unsafe package member"):
            extract_package(evil, self.root / "out")
        self.assertFalse((self.root / "escape.txt").exists())

    def test_extraction_requires_exactly_one_provenance(self):
        pkg = make_zip({"a/provenance.json": b"{}", "b/provenance.json": b"{}"})
        with self.assertRaisesRegex(FetchError, "expected one provenance.json"):
            extract_package(pkg, self.root / "out2")

    def test_end_to_end_with_fake_api_and_mismatched_package_fails_closed(self):
        package = make_zip({"provenance.json": b"{}"})
        outer = make_zip({PACKAGE_ZIP_NAME: package})
        listing = {"artifacts": [self.artifact(9, "2026-12-04T00:00:00Z")]}
        archive = self.root / "archive" / PACKAGE_ZIP_NAME
        with self.assertRaisesRegex(FetchError, "does not match the pinned"):
            fetch(
                "owner/repo", self.root / "pkg", archive,
                get_json=lambda endpoint: listing,
                get_bytes=lambda endpoint: outer,
            )
        self.assertFalse(archive.exists(), "an unverified package must never be written as the archive")

    def test_end_to_end_accepts_exact_pinned_package(self):
        package = make_zip({"provenance.json": b"{}"})
        outer = make_zip({PACKAGE_ZIP_NAME: package})
        listing = {"artifacts": [self.artifact(9, "2026-12-04T00:00:00Z")]}
        calls = []

        def get_bytes(endpoint):
            calls.append(endpoint)
            return outer

        with mock.patch.object(fetch_mod, "PACKAGE_ZIP_SHA256", hashlib.sha256(package).hexdigest()):
            root = fetch(
                "owner/repo", self.root / "pkg2", self.root / "archive2" / PACKAGE_ZIP_NAME,
                get_json=lambda endpoint: listing,
                get_bytes=get_bytes,
            )
        self.assertEqual(calls, ["repos/owner/repo/actions/artifacts/9/zip"])
        self.assertTrue((root / "provenance.json").is_file())
        self.assertEqual(json.loads((root / "provenance.json").read_text()), {})

    def test_listing_request_targets_the_preserved_artifact_name(self):
        seen = []

        def get_json(endpoint):
            seen.append(endpoint)
            return {"artifacts": []}

        with self.assertRaises(FetchError):
            fetch("owner/repo", self.root / "p", self.root / "a.zip", get_json=get_json, get_bytes=lambda e: b"")
        self.assertIn(f"name={PRESERVED_ARTIFACT_NAME}", seen[0])


if __name__ == "__main__":
    unittest.main()
