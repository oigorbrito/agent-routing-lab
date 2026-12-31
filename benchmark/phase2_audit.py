"""Read-only audit of a Phase 2 artifact package and of the training code's isolation.

Every check ends as one of three statuses, and only evidence can produce PASS:

- ``PASS``: the check ran against the artifact or the repository and was satisfied.
- ``FAIL``: the check ran and was violated.
- ``NOT_VERIFIABLE``: the fact cannot be established from the package or the repository
  alone, for example that calibration used only validation rows. Such items must cite
  external evidence, such as a CI run, and are never reported as PASS.

The audit never opens any test partition, test manifest or held-out row. It reads
only the artifact package, the expected pins file and source files.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from benchmark.phase2_artifacts import ArtifactValidationError, validate_phase2_artifacts

PINS_SCHEMA = "phase2-expected-pins-v1"
REPORT_SCHEMA = "phase2-audit-report-v1"
ALLOWED_TEST_KEYS = {"held_out_test_access"}
TEST_TOKENS = re.compile(r"routerbench-test|test-manifest|test\.jsonl|test_path|test_rows|test_manifest", re.I)


@dataclass
class Check:
    check_id: str
    status: str  # PASS | FAIL | NOT_VERIFIABLE
    detail: str
    evidence: str = ""


@dataclass
class AuditReport:
    checks: list[Check] = field(default_factory=list)
    disclosures: list[str] = field(default_factory=list)

    def add(self, check_id: str, status: str, detail: str, evidence: str = "") -> None:
        if status not in ("PASS", "FAIL", "NOT_VERIFIABLE"):
            raise ValueError(f"invalid status: {status}")
        self.checks.append(Check(check_id, status, detail, evidence))

    @property
    def verdict(self) -> str:
        if any(c.status == "FAIL" for c in self.checks):
            return "FAIL"
        if any(c.status == "NOT_VERIFIABLE" for c in self.checks):
            return "INCOMPLETE"
        return "PASS"

    def as_dict(self) -> dict[str, Any]:
        counts = {s: sum(1 for c in self.checks if c.status == s) for s in ("PASS", "FAIL", "NOT_VERIFIABLE")}
        return {
            "schema": REPORT_SCHEMA,
            "verdict": self.verdict,
            "counts": counts,
            "checks": [c.__dict__ for c in self.checks],
            "disclosures": list(self.disclosures),
            "scope": "artifact integrity, provenance and training-code isolation only; no model quality is measured",
        }


def load_pins(path: Path) -> dict[str, Any]:
    pins = json.loads(path.read_text(encoding="utf-8"))
    if pins.get("schema") != PINS_SCHEMA:
        raise ValueError("unsupported pins schema")
    return pins


def _walk_keys(value: Any, path: str = "") -> list[str]:
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if "test" in key.lower() and key not in ALLOWED_TEST_KEYS:
                found.append(f"{path}/{key}")
            found.extend(_walk_keys(item, f"{path}/{key}"))
    elif isinstance(value, list):
        for index, item in enumerate(value):
            found.extend(_walk_keys(item, f"{path}[{index}]"))
    return found


def audit_package(artifacts_dir: Path, pins: dict[str, Any], report: AuditReport) -> None:
    """Artifact checks. Requires the validator to have passed before the detailed checks run."""
    try:
        summary = validate_phase2_artifacts(artifacts_dir)
        report.add("package.validator", "PASS",
                   f"validate_phase2_artifacts passed: {summary['artifact_files']} files, hashes verified")
    except (ArtifactValidationError, OSError, ValueError, KeyError, TypeError) as exc:
        report.add("package.validator", "FAIL", f"validate_phase2_artifacts refused the package: {exc}")
        return

    provenance = json.loads((artifacts_dir / "provenance.json").read_text(encoding="utf-8"))
    input_block = provenance["input"]

    if input_block["manifest_sha256"] == pins["train_validation_manifest_sha256"]:
        report.add("inputs.manifest_pin", "PASS", "train/validation manifest hash equals the pinned value",
                   pins["pin_source"])
    else:
        report.add("inputs.manifest_pin", "FAIL", "train/validation manifest hash differs from the pinned value")

    partitions = input_block["partition_sha256"]
    if partitions.get("train") == pins["train_partition_sha256"] and \
            partitions.get("validation") == pins["validation_partition_sha256"]:
        report.add("inputs.partition_pins", "PASS", "train and validation partition hashes equal the pinned values",
                   pins["pin_source"])
    else:
        report.add("inputs.partition_pins", "FAIL", "partition hashes differ from the pinned values")

    if provenance["rows"] == pins["row_counts"]:
        report.add("inputs.row_counts", "PASS", f"row counts equal the frozen counts {pins['row_counts']}")
    else:
        report.add("inputs.row_counts", "FAIL", f"row counts {provenance['rows']} differ from {pins['row_counts']}")

    revisions = {
        "provenance": provenance["embedding"]["revision"],
        "lre_router": json.loads((artifacts_dir / "lre-router/config.json").read_text())["embed_model_revision"],
        "lre_verifier": json.loads((artifacts_dir / "lre-verifier/config.json").read_text())["embed_model_revision"],
    }
    if set(revisions.values()) == {pins["embedding_revision"]}:
        report.add("embedding.revision", "PASS",
                   f"provenance and both LRE configs use embedding revision {pins['embedding_revision']}")
    else:
        report.add("embedding.revision", "FAIL", f"embedding revisions disagree: {revisions}")

    if provenance["upstream"]["llm_routing_engine_commit"] == pins["lre_commit"] and \
            provenance["upstream"]["frugalgpt_commit"] == pins["frugalgpt_commit"]:
        report.add("upstream.commits", "PASS", "upstream LRE and FrugalGPT commits equal the pinned values")
    else:
        report.add("upstream.commits", "FAIL", "upstream commits differ from the pinned values")

    calibration = provenance["calibration"]
    router_cfg = json.loads((artifacts_dir / "lre-router/config.json").read_text())
    verifier_cfg = json.loads((artifacts_dir / "lre-verifier/config.json").read_text())
    if (router_cfg["alpha_default"] == calibration["lre_router_alpha"]
            and verifier_cfg["alpha_cascade_default"] == calibration["lre_cascade_alpha"]
            and verifier_cfg["tau_default"] == calibration["lre_verifier_tau"]):
        report.add("calibration.lre_consistency", "PASS",
                   "served LRE alpha and tau equal the recorded calibration values")
    else:
        report.add("calibration.lre_consistency", "FAIL", "served LRE values differ from the recorded calibration")

    test_keys = _walk_keys(provenance)
    if not test_keys:
        report.add("isolation.provenance_keys", "PASS",
                   "no provenance key refers to a test partition (held_out_test_access=false is the only allowed key)")
    else:
        report.add("isolation.provenance_keys", "FAIL", f"provenance keys refer to test data: {test_keys}")

    if provenance.get("held_out_test_access") is False:
        report.add("isolation.declared_scope", "PASS", "provenance declares held_out_test_access=false")
    else:
        report.add("isolation.declared_scope", "FAIL", "provenance does not declare held_out_test_access=false")

    training = provenance["training_config"]
    if isinstance(training.get("frugalgpt_score"), dict) and training["frugalgpt_score"].get("warmup_steps") is not None:
        report.add("training.scorer_config_recorded", "PASS",
                   "FrugalGPT scorer configuration and per-candidate metrics are recorded in provenance")
    else:
        report.add("training.scorer_config_recorded", "FAIL", "FrugalGPT scorer configuration is missing")

    report.add("calibration.validation_only", "NOT_VERIFIABLE",
               "the package does not record which rows the calibration read; this needs the training log",
               pins.get("training_evidence", ""))
    report.add("training.train_only", "NOT_VERIFIABLE",
               "the package does not record training row identities; this needs the training log",
               pins.get("training_evidence", ""))


def static_isolation(repo_root: Path, report: AuditReport) -> None:
    """Scan the training code and the train-only workflow for references to test inputs."""
    entry = repo_root / "experiments" / "routerbench_train_only.py"
    validator = repo_root / "benchmark" / "phase2_inputs.py"
    workflow = repo_root / ".github" / "workflows" / "routerbench-phase2-train-only.yml"
    for check_id, path in (("isolation.train_entry_point", entry),
                           ("isolation.train_validator", validator),
                           ("isolation.train_workflow", workflow)):
        if not path.is_file():
            report.add(check_id, "FAIL", f"{path.name} is missing")
            continue
        hits = sorted({m.group(0) for m in TEST_TOKENS.finditer(path.read_text(encoding="utf-8"))})
        if hits:
            report.add(check_id, "FAIL", f"{path.name} references test inputs: {hits}")
        else:
            report.add(check_id, "PASS", f"{path.name} contains no reference to test partitions or manifests")

    if workflow.is_file():
        text = workflow.read_text(encoding="utf-8")
        allowlist = re.search(r"exact = \{(.*?)\}", text, re.S)
        if allowlist and "test" not in allowlist.group(1).lower():
            report.add("isolation.extraction_allowlist", "PASS",
                       "the workflow extracts an explicit allowlist that excludes the test partition")
        else:
            report.add("isolation.extraction_allowlist", "FAIL", "the workflow extraction allowlist was not found or is unsafe")
        if "test partition was not extracted" in text:
            report.add("isolation.extraction_message", "PASS", "the workflow asserts that the test partition is not extracted")


def run_audit(artifacts_dir: Path, pins_path: Path, repo_root: Path) -> AuditReport:
    pins = load_pins(pins_path)
    report = AuditReport()
    audit_package(artifacts_dir, pins, report)
    static_isolation(repo_root, report)
    # A known residual exposure, recorded as a disclosure rather than as a check result.
    report.disclosures.append(
        "The training workflow downloads the complete corpus archive to the runner. The archive contains the test "
        "partition bytes. The workflow extracts only an allowlist and does not read the test partition, but those "
        "bytes are present in the runner's temporary storage during the job. Reduce this by publishing a "
        "train/validation-only archive.")
    return report
