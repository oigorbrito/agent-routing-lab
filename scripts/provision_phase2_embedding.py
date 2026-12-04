#!/usr/bin/env python3
"""Provision the exact embedding snapshot required by RouterBench Phase 2 LRE artifacts."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import shutil

from benchmark.phase2_artifacts import validate_phase2_artifacts
from benchmark.phase2_inputs import EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def provision_embedding(package_dir: Path, output_dir: Path, snapshot_dir: Path | None = None) -> dict:
    package_dir, output_dir = package_dir.resolve(), output_dir.resolve()
    summary = validate_phase2_artifacts(package_dir)
    if summary.get("status") != "valid" or summary.get("artifact_hashes_verified") is not True:
        raise ValueError("Phase 2 package failed hash validation")
    provenance = json.loads((package_dir / "provenance.json").read_text(encoding="utf-8"))
    embedding = provenance.get("embedding", {})
    if (embedding.get("model_id"), embedding.get("revision")) != (
        EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION
    ):
        raise ValueError("Phase 2 embedding provenance differs from the frozen model revision")
    if snapshot_dir is None:
        from huggingface_hub import snapshot_download
        snapshot_dir = Path(snapshot_download(
            repo_id=EXPECTED_EMBED_MODEL_ID,
            revision=EXPECTED_EMBED_REVISION,
        ))
    snapshot_dir = Path(snapshot_dir).resolve()
    if not snapshot_dir.is_dir():
        raise ValueError(f"embedding snapshot directory not found: {snapshot_dir}")
    # The training input artifact carried the canonical runtime-only file
    # manifest. Pin its bytes through provenance, then ignore unrelated files
    # that Hugging Face may add to the same immutable repository snapshot.
    source_manifest_path = Path(__file__).resolve().parents[1] / "benchmark" / "phase2_embedding_manifest.json"
    source_manifest_sha = file_hash(source_manifest_path)
    if source_manifest_sha != embedding.get("manifest_sha256"):
        raise ValueError(
            "committed embedding file manifest does not match training provenance; "
            f"expected={embedding.get('manifest_sha256')}, actual={source_manifest_sha}"
        )
    source_manifest = json.loads(source_manifest_path.read_text(encoding="utf-8"))
    if (source_manifest.get("repo_id"), source_manifest.get("revision")) != (
        EXPECTED_EMBED_MODEL_ID, EXPECTED_EMBED_REVISION
    ):
        raise ValueError("committed embedding file manifest has an unexpected model ID/revision")
    expected_files = source_manifest.get("files")
    if not isinstance(expected_files, dict) or not expected_files:
        raise ValueError("committed embedding file manifest is empty or malformed")

    actual = {}
    for relative, expected_hash in sorted(expected_files.items()):
        relative_path = Path(relative)
        if (relative_path.is_absolute() or ".." in relative_path.parts
                or "\\" in relative or not isinstance(expected_hash, str)
                or len(expected_hash) != 64):
            raise ValueError(f"unsafe or malformed path/hash in embedding manifest: {relative!r}")
        source = snapshot_dir / relative_path
        if not source.is_file():
            raise ValueError(f"pinned embedding runtime file is missing: {relative}")
        actual[relative] = file_hash(source)
        if actual[relative] != expected_hash:
            raise ValueError(
                f"pinned embedding file hash mismatch for {relative}: "
                f"expected={expected_hash}, actual={actual[relative]}"
            )

    tree_sha = hashlib.sha256(json.dumps(actual, sort_keys=True).encode("utf-8")).hexdigest()
    if tree_sha != embedding.get("snapshot_tree_sha256") or tree_sha != source_manifest.get("tree_sha256"):
        raise ValueError(
            "downloaded embedding runtime tree hash differs from the trained artifact; "
            f"expected={embedding.get('snapshot_tree_sha256')}, actual={tree_sha}"
        )
    required = {"config.json", "modules.json", "tokenizer.json", "1_Pooling/config.json"}
    if not required.issubset(actual) or not ({"model.safetensors", "pytorch_model.bin"} & set(actual)):
        raise ValueError("pinned embedding snapshot is missing required Sentence-Transformers runtime files")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty embedding output: {output_dir}")
    output_dir.mkdir(parents=True, exist_ok=True)
    for relative in sorted(actual):
        source = snapshot_dir / relative
        destination = output_dir / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, destination)
    manifest = {
        "repo_id": EXPECTED_EMBED_MODEL_ID,
        "revision": EXPECTED_EMBED_REVISION,
        "tree_sha256": tree_sha,
        "manifest_sha256": source_manifest_sha,
        "files": actual,
        "source_phase2_artifact_schema": provenance["schema_version"],
        "held_out_test_access": False,
    }
    (output_dir / "routerbench-embedding-manifest.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--snapshot-dir", type=Path,
                        help="Optional existing local snapshot; otherwise fetch the pinned revision")
    args = parser.parse_args()
    manifest = provision_embedding(args.package_dir, args.output_dir, args.snapshot_dir)
    print(json.dumps({
        "status": "provisioned",
        "model_id": manifest["repo_id"],
        "revision": manifest["revision"],
        "tree_sha256": manifest["tree_sha256"],
        "files": len(manifest["files"]),
        "output_dir": str(args.output_dir.resolve()),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
