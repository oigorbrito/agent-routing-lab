#!/usr/bin/env python3
"""Convert a validated RouterBench Phase 2 package into native FrugalGPT layout.

The conversion is lossless for scorer weights and calibrated strategy values.
It does not train, recalibrate, access held-out data, or invoke model providers.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil

from benchmark.phase2_artifacts import validate_phase2_artifacts
from benchmark.phase2_inputs import EXPECTED_MODEL_PAIR

TOKENIZER_REPO = "distilbert/distilbert-base-uncased"
TOKENIZER_REVISION = "12040accade4e8a0f71eabdb258fecc2e7e948be"


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _safe_service_id(service_id: str) -> Path:
    path = PurePosixPath(service_id)
    if (not service_id or path.is_absolute() or ".." in path.parts
            or "." in path.parts or "\\" in service_id or ":" in service_id):
        raise ValueError(f"unsafe FrugalGPT service ID: {service_id!r}")
    return Path(*path.parts)


def provision_native_layout(package_dir: Path, output_dir: Path, tokenizer_dir: Path) -> dict:
    """Create a native LLMCascade.load directory from a hash-validated package."""
    package_dir = package_dir.resolve()
    output_dir = output_dir.resolve()
    tokenizer_dir = tokenizer_dir.resolve()

    summary = validate_phase2_artifacts(package_dir)
    if summary.get("status") != "valid" or summary.get("artifact_hashes_verified") is not True:
        raise ValueError("Phase 2 package did not pass its fail-closed hash validator")

    provenance = json.loads((package_dir / "provenance.json").read_text(encoding="utf-8"))
    if provenance.get("held_out_test_access") is not False:
        raise ValueError("package provenance does not explicitly deny held-out/test access")
    policy = json.loads((package_dir / "frugalgpt-policy.json").read_text(encoding="utf-8"))
    strategy = json.loads((package_dir / "frugalgpt-strategy.json").read_text(encoding="utf-8"))
    model_ids = policy.get("model_ids")
    expected = list(EXPECTED_MODEL_PAIR.values())
    if model_ids != expected:
        raise ValueError(f"FrugalGPT model order differs from frozen weak-to-strong pair: {model_ids!r}")
    budget_key = str(policy["budget"])
    budget_item = strategy.get("budget", {}).get(budget_key)
    if not isinstance(budget_item, dict) or budget_item.get("model_list") != expected:
        raise ValueError("strategy does not contain the exact calibrated weak-to-strong model pair")
    if budget_item.get("thres_list") != policy.get("thresholds"):
        raise ValueError("strategy thresholds differ from validated calibration policy")
    if budget_item.get("quantile") != policy.get("quantiles"):
        raise ValueError("strategy quantiles differ from validated calibration policy")

    if not tokenizer_dir.is_dir():
        raise ValueError(f"tokenizer snapshot directory does not exist: {tokenizer_dir}")
    required_tokenizer_files = ("tokenizer.json", "tokenizer_config.json", "vocab.txt")
    missing = [name for name in required_tokenizer_files if not (tokenizer_dir / name).is_file()]
    if missing:
        raise ValueError(f"pinned tokenizer snapshot is incomplete; missing={missing}")

    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty output directory: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    native_dir = output_dir / "native-cascade"
    native_dir.mkdir()
    for index, service_id in enumerate(expected):
        source = package_dir / "frugalgpt-scorers" / f"candidate-{index}" / "model"
        config = source / "config.json"
        weights = source / "model.safetensors"
        if not config.is_file() or not weights.is_file():
            raise ValueError(f"trained scorer is incomplete for candidate-{index}: {source}")
        config_data = json.loads(config.read_text(encoding="utf-8"))
        # Transformers serializes classifier cardinality through id2label/label2id;
        # the derived config.num_labels property need not appear as a literal key.
        # The native smoke validates the instantiated head (num_labels == 2).
        if config_data.get("model_type") != "distilbert":
            raise ValueError(f"scorer {service_id!r} must use the DistilBERT architecture")
        destination = native_dir / _safe_service_id(service_id)
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(source, destination)
    (native_dir / "cascade_strategy.json").write_text(
        json.dumps(strategy, indent=2) + "\n", encoding="utf-8"
    )
    # Keep tokenizer outside native-cascade: upstream loadmodelnames() treats
    # every leaf directory below native-cascade as a scorer.
    tokenizer_target = output_dir / "tokenizer"
    shutil.copytree(tokenizer_dir, tokenizer_target)
    files = {
        path.relative_to(output_dir).as_posix(): _hash_file(path)
        for path in sorted(output_dir.rglob("*")) if path.is_file()
    }
    manifest = {
        "schema": "routerbench-frugalgpt-native-runtime-v1",
        "source_phase2_schema": provenance["schema_version"],
        "source_phase2_artifact_files": summary["artifact_files"],
        "model_ids": expected,
        "budget": float(policy["budget"]),
        "thresholds": policy["thresholds"],
        "quantiles": policy["quantiles"],
        "tokenizer": {"repo_id": TOKENIZER_REPO, "revision": TOKENIZER_REVISION},
        "files_sha256": files,
        "held_out_test_access": False,
        "provider_calls": False,
    }
    (output_dir / "runtime-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--tokenizer-dir", type=Path,
                        help="Local tokenizer snapshot at the pinned revision")
    parser.add_argument("--download-tokenizer", action="store_true",
                        help="Download the small public tokenizer snapshot at the pinned revision")
    args = parser.parse_args()
    if bool(args.tokenizer_dir) == bool(args.download_tokenizer):
        parser.error("provide exactly one of --tokenizer-dir or --download-tokenizer")
    if args.download_tokenizer:
        from huggingface_hub import snapshot_download
        tokenizer_dir = Path(snapshot_download(
            repo_id=TOKENIZER_REPO, revision=TOKENIZER_REVISION,
            allow_patterns=["tokenizer.json", "tokenizer_config.json",
                            "special_tokens_map.json", "vocab.txt"],
        ))
    else:
        tokenizer_dir = args.tokenizer_dir
    manifest = provision_native_layout(args.package_dir, args.output_dir, tokenizer_dir)
    print(json.dumps({
        "status": "provisioned",
        "native_cascade_dir": str(args.output_dir.resolve() / "native-cascade"),
        "tokenizer_dir": str(args.output_dir.resolve() / "tokenizer"),
        "runtime_manifest": str(args.output_dir.resolve() / "runtime-manifest.json"),
        "model_ids": manifest["model_ids"],
        "budget": manifest["budget"],
        "tokenizer_revision": TOKENIZER_REVISION,
        "files_verified": len(manifest["files_sha256"]),
        "provider_calls": False,
        "held_out_test_access": False,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
