"""Tests for the read-only Phase 2 audit. Synthetic packages and temporary repositories only."""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from benchmark.phase2_audit import AuditReport, load_pins, run_audit
from benchmark.phase2_inputs import EXPECTED_EMBED_REVISION, EXPECTED_LRE_COMMIT
from tests.test_phase2_loader import FRUGAL, write_valid_package

REAL_PINS = Path(__file__).resolve().parents[1] / "docs" / "phase2-pins.json"


def synthetic_pins(tmp: Path) -> Path:
    pins = {
        "schema": "phase2-expected-pins-v1",
        "pin_source": "synthetic fixture",
        "train_validation_manifest_sha256": "a" * 64,
        "train_partition_sha256": "d" * 64,
        "validation_partition_sha256": "e" * 64,
        "row_counts": {"train": 10, "validation": 2},
        "embedding_model_id": "sentence-transformers/all-MiniLM-L6-v2",
        "embedding_revision": EXPECTED_EMBED_REVISION,
        "lre_commit": EXPECTED_LRE_COMMIT,
        "frugalgpt_commit": FRUGAL,
        "training_evidence": "synthetic fixture: no training log exists",
    }
    path = tmp / "pins.json"
    path.write_text(json.dumps(pins), encoding="utf-8")
    return path


def synthetic_repo(root: Path, entry_text: str = "print('train only')\n") -> None:
    (root / "experiments").mkdir(parents=True, exist_ok=True)
    (root / "experiments" / "routerbench_train_only.py").write_text(entry_text, encoding="utf-8")
    (root / "benchmark").mkdir(parents=True, exist_ok=True)
    (root / "benchmark" / "phase2_inputs.py").write_text("EXPECTED = 1\n", encoding="utf-8")
    (root / ".github" / "workflows").mkdir(parents=True, exist_ok=True)
    (root / ".github" / "workflows" / "routerbench-phase2-train-only.yml").write_text(
        'exact = {\n    "routerbench/output/routerbench-train.jsonl",\n}\n'
        'print(f"Extracted {len(selected)} allowlisted files; test partition was not extracted.")\n',
        encoding="utf-8")


def status_of(report: AuditReport, check_id: str) -> str:
    return next(c.status for c in report.checks if c.check_id == check_id)


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.package = self.root / "package"
        write_valid_package(self.package)
        self.pins = synthetic_pins(self.root)
        self.repo = self.root / "repo"
        synthetic_repo(self.repo)

    def tearDown(self):
        self.temp.cleanup()

    def audit(self, pins=None):
        return run_audit(self.package, pins or self.pins, self.repo)

    def test_consistent_package_passes_all_verifiable_checks(self):
        report = self.audit()
        self.assertEqual(status_of(report, "package.validator"), "PASS")
        self.assertEqual(status_of(report, "inputs.manifest_pin"), "PASS")
        self.assertEqual(status_of(report, "embedding.revision"), "PASS")
        self.assertEqual(status_of(report, "isolation.train_entry_point"), "PASS")
        self.assertEqual(report.as_dict()["counts"]["FAIL"], 0)

    def test_runtime_row_identity_is_not_claimed_as_pass(self):
        report = self.audit()
        self.assertEqual(status_of(report, "calibration.validation_only"), "NOT_VERIFIABLE")
        self.assertEqual(status_of(report, "training.train_only"), "NOT_VERIFIABLE")
        self.assertEqual(report.verdict, "INCOMPLETE")

    def test_verdict_is_pass_only_when_nothing_is_failed_or_unverified(self):
        report = AuditReport()
        report.add("a", "PASS", "ok")
        self.assertEqual(report.verdict, "PASS")
        report.add("b", "NOT_VERIFIABLE", "needs log")
        self.assertEqual(report.verdict, "INCOMPLETE")
        report.add("c", "FAIL", "broken")
        self.assertEqual(report.verdict, "FAIL")

    def test_manifest_pin_mismatch_fails(self):
        pins = json.loads(self.pins.read_text(encoding="utf-8"))
        pins["train_validation_manifest_sha256"] = "b" * 64
        other = self.root / "other-pins.json"
        other.write_text(json.dumps(pins), encoding="utf-8")
        self.assertEqual(status_of(self.audit(other), "inputs.manifest_pin"), "FAIL")

    def test_partition_and_row_count_pins_are_checked(self):
        pins = json.loads(self.pins.read_text(encoding="utf-8"))
        pins["validation_partition_sha256"] = "f" * 64
        pins["row_counts"] = {"train": 99, "validation": 2}
        other = self.root / "other-pins.json"
        other.write_text(json.dumps(pins), encoding="utf-8")
        report = self.audit(other)
        self.assertEqual(status_of(report, "inputs.partition_pins"), "FAIL")
        self.assertEqual(status_of(report, "inputs.row_counts"), "FAIL")

    def test_tampered_artifact_fails_the_package_validator_and_stops_detailed_checks(self):
        (self.package / "lre-verifier" / "weights.npz").write_bytes(b"tampered")
        report = self.audit()
        self.assertEqual(status_of(report, "package.validator"), "FAIL")
        self.assertNotIn("inputs.manifest_pin", [c.check_id for c in report.checks])

    def test_provenance_key_referring_to_test_data_fails(self):
        path = self.package / "provenance.json"
        provenance = json.loads(path.read_text(encoding="utf-8"))
        provenance["input"]["test_partition_rows"] = 7303
        path.write_text(json.dumps(provenance), encoding="utf-8")
        # Regenerate the hash map so the validator still passes and only the isolation check can fail.
        files = {p.relative_to(self.package).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in sorted(self.package.rglob("*")) if p.is_file() and p.name != "provenance.json"}
        provenance["artifacts_sha256"] = files
        path.write_text(json.dumps(provenance), encoding="utf-8")
        report = self.audit()
        self.assertEqual(status_of(report, "isolation.provenance_keys"), "FAIL")

    def test_training_entry_point_referencing_test_input_fails(self):
        synthetic_repo(self.repo, entry_text="args.test_manifest = 'routerbench-test-manifest.json'\n")
        self.assertEqual(status_of(self.audit(), "isolation.train_entry_point"), "FAIL")

    def test_missing_entry_point_fails(self):
        (self.repo / "experiments" / "routerbench_train_only.py").unlink()
        self.assertEqual(status_of(self.audit(), "isolation.train_entry_point"), "FAIL")

    def test_archive_disclosure_is_recorded_without_changing_the_verdict(self):
        report = self.audit().as_dict()
        self.assertTrue(any("complete corpus archive" in text for text in report["disclosures"]))
        self.assertNotIn("archive", " ".join(c["check_id"] for c in report["checks"]))

    def test_audit_never_reads_test_named_files(self):
        # A test file with invalid content sits in the repository. The audit must not open it.
        (self.repo / "routerbench-test.jsonl").write_text("{not json", encoding="utf-8")
        (self.repo / "routerbench-test-manifest.json").write_text("{not json", encoding="utf-8")
        report = self.audit()
        # Had the file been parsed, its invalid JSON would surface in some check detail.
        details = " ".join(c.detail for c in report.checks)
        self.assertNotIn("JSON", details)
        self.assertEqual(status_of(report, "package.validator"), "PASS")

    def test_real_pins_file_is_well_formed(self):
        pins = load_pins(REAL_PINS)
        self.assertEqual(pins["row_counts"], {"train": 26266, "validation": 2925})
        for key in ("train_validation_manifest_sha256", "train_partition_sha256", "validation_partition_sha256"):
            self.assertEqual(len(pins[key]), 64)
        self.assertEqual(pins["embedding_revision"], "119db08db89d1ebea18d6ca349f22ef21052e0d5")


if __name__ == "__main__":
    unittest.main()
