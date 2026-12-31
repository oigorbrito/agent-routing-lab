#!/usr/bin/env python3
"""Write SHA-256 manifests for the distribution files in a directory.

    python scripts/release_manifest.py --dist dist --commit <git-sha> --version 0.0.1

Writes SHA256SUMS (sha256sum-compatible) and MANIFEST.json (version, commit, files).
It reads the files only. It does not contact the network.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dist", type=Path, required=True)
    parser.add_argument("--commit", required=True)
    parser.add_argument("--version", required=True)
    args = parser.parse_args()
    files = sorted(p for p in args.dist.iterdir() if p.is_file() and p.name not in {"SHA256SUMS", "MANIFEST.json"})
    if not files:
        raise SystemExit("no distribution files found")
    entries = [{"name": p.name, "bytes": p.stat().st_size, "sha256": sha256(p)} for p in files]
    (args.dist / "SHA256SUMS").write_text(
        "".join(f"{e['sha256']}  {e['name']}\n" for e in entries), encoding="utf-8", newline="\n")
    manifest = {
        "project": "agent-routing-lab",
        "version": args.version,
        "source_commit": args.commit,
        "files": entries,
        "not_included": ["trained Phase 2 artifacts (redistribution not authorized)", "provider credentials", "held-out data"],
    }
    (args.dist / "MANIFEST.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8", newline="\n")
    for e in entries:
        print(f"{e['sha256']}  {e['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
