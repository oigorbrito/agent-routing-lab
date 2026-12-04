#!/usr/bin/env python3
"""Fetch the retained, hash-pinned RouterBench Phase 2 training package for CI.

The original Actions artifact expires (retention is one day), so the workflows
must not name it. This script finds the newest unexpired copy of the preserved
package by artifact name, unwraps the Actions ZIP, and verifies the inner
package ZIP against a pinned SHA-256 before extracting it. Integrity is anchored
on the package hash, not on artifact identity, so any retained copy that matches
the pin is accepted and any other copy fails closed.

Usage (CI):
    python scripts/fetch_phase2_package.py --output-dir DIR --archive-path FILE.zip

Prints the package root (the directory containing provenance.json).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Sequence

PRESERVED_ARTIFACT_NAME = "routerbench-phase2-trained-artifacts-preserved"
PACKAGE_ZIP_NAME = "routerbench-phase2.zip"
PACKAGE_ZIP_SHA256 = "e6de2225849de3dc26e0e2019090284de91308aa462481a8501b0bc5f6a6c0c2"


class FetchError(RuntimeError):
    """Raised when no verifiable package can be obtained."""


def select_artifact(listing: dict) -> dict:
    """Return the newest unexpired, non-empty preserved-package artifact."""
    candidates = [
        item for item in listing.get("artifacts", [])
        if item.get("name") == PRESERVED_ARTIFACT_NAME
        and not item.get("expired")
        and int(item.get("size_in_bytes") or 0) > 0
    ]
    if not candidates:
        raise FetchError(f"no unexpired artifact named {PRESERVED_ARTIFACT_NAME!r} is available")
    return max(candidates, key=lambda item: item["created_at"])


def unwrap_package(outer: bytes) -> bytes:
    """Return the inner package ZIP from the Actions artifact wrapper."""
    with zipfile.ZipFile(io.BytesIO(outer)) as bundle:
        names = bundle.namelist()
        if names == [PACKAGE_ZIP_NAME]:
            return bundle.read(PACKAGE_ZIP_NAME)
    raise FetchError(f"unexpected artifact contents: {names}")


def verify_package(package: bytes) -> None:
    digest = hashlib.sha256(package).hexdigest()
    if digest != PACKAGE_ZIP_SHA256:
        raise FetchError(f"package SHA-256 {digest} does not match the pinned {PACKAGE_ZIP_SHA256}")


def extract_package(package: bytes, output_dir: Path) -> Path:
    """Safely extract the verified package and return the single package root."""
    output_dir.mkdir(parents=True, exist_ok=False)
    with zipfile.ZipFile(io.BytesIO(package)) as bundle:
        for info in bundle.infolist():
            path = PurePosixPath(info.filename)
            if path.is_absolute() or ".." in path.parts or "\\" in info.filename:
                raise FetchError(f"unsafe package member: {info.filename!r}")
        bundle.extractall(output_dir)
    roots = list(output_dir.rglob("provenance.json"))
    if len(roots) != 1:
        raise FetchError(f"expected one provenance.json, found {len(roots)}")
    return roots[0].parent


def _gh_json(args: Sequence[str]) -> dict:
    return json.loads(_gh_bytes(args).decode("utf-8"))


def _gh_bytes(args: Sequence[str]) -> bytes:
    completed = subprocess.run(["gh", "api", *args], check=True, capture_output=True)
    return completed.stdout


def fetch(
    repository: str,
    output_dir: Path,
    archive_path: Path,
    *,
    get_json: Callable[[str], dict] = lambda endpoint: _gh_json([endpoint]),
    get_bytes: Callable[[str], bytes] = lambda endpoint: _gh_bytes([endpoint]),
) -> Path:
    listing = get_json(f"repos/{repository}/actions/artifacts?name={PRESERVED_ARTIFACT_NAME}&per_page=100")
    artifact = select_artifact(listing)
    outer = get_bytes(f"repos/{repository}/actions/artifacts/{artifact['id']}/zip")
    package = unwrap_package(outer)
    verify_package(package)
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    archive_path.write_bytes(package)
    return extract_package(package, output_dir)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--archive-path", type=Path, required=True)
    parser.add_argument("--repository", default=os.environ.get("GITHUB_REPOSITORY", ""))
    args = parser.parse_args(argv)
    if not args.repository or "/" not in args.repository:
        print("GITHUB_REPOSITORY (owner/name) is required", file=sys.stderr)
        return 2
    try:
        root = fetch(args.repository, args.output_dir, args.archive_path)
    except (FetchError, subprocess.CalledProcessError, zipfile.BadZipFile) as exc:
        print(f"Phase 2 package fetch failed closed: {exc}", file=sys.stderr)
        return 1
    print(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
