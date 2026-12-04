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
    actual = {
        path.relative_to(snapshot_dir).as_posix(): file_hash(path)
        for path in sorted(snapshot_dir.rglob("*"))
        if path.is_file()
        and not any(part.startswith(".") for part in path.relative_to(snapshot_dir).parts)
    }
    tree_sha = hashlib.sha256(json.dumps(actual, sort_keys=True).encode("utf-8")).hexdigest()
    if tree_sha != embedding.get("snapshot_tree_sha256"):
        raise ValueError(
            "downloaded embedding snapshot tree hash differs from the trained artifact; "
            f"expected={embedding.get('snapshot_tree_sha256')}, actual={tree_sha}"
        )
    required = {"config.json", "modules.json", "tokenizer.json", "1_Pooling/config.json"}
    if not required.issubset(actual) or not ({"model.safetensors", "pytorch_model.bin"} & set(actual)):
        raise ValueError("pinned embedding snapshot is missing required Sentence-Transformers runtime files")
    if output_dir.exists() and any(output_dir.iterdir()):
        raise FileExistsError(f"refusing to overwrite non-empty embedding output: {output_dir}")
    shutil.copytree(snapshot_dir, output_dir, ignore=shutil.ignore_patterns(".cache"))
    manifest = {
        "repo_id": EXPECTED_EMBED_MODEL_ID,
        "revision": EXPECTED_EMBED_REVISION,
        "tree_sha256": tree_sha,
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
