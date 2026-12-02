#!/usr/bin/env python3
"""Provision Stanford's original FrugalGPT HEADLINES strategy/scorer bundle.

The upstream README points to this exact DataHolder v0.0.1 release asset.
The release does not publish a SHA-256 digest; this tool therefore verifies
the published byte size, ZIP CRCs, safe member paths, and strategy presence,
but does not claim cryptographic authenticity.
"""
from __future__ import annotations

import argparse
import os
from pathlib import Path, PurePosixPath
import tempfile
from urllib.request import urlopen
import zipfile

ARCHIVE_URL = "https://github.com/lchen001/DataHolder/releases/download/v0.0.1/HEADLINES.zip"
EXPECTED_SIZE = 988_008_509
EXPECTED_ARCHIVE = "HEADLINES.zip"


def validate_member_names(names: list[str]) -> str:
    """Validate ZIP paths and return the single cascade_strategy.json member."""
    strategy_members: list[str] = []
    for name in names:
        path = PurePosixPath(name)
        if (not name or path.is_absolute() or ".." in path.parts
                or "\\" in name or (path.parts and ":" in path.parts[0])):
            raise ValueError(f"unsafe ZIP member path: {name!r}")
        if name.endswith("/cascade_strategy.json") or name == "cascade_strategy.json":
            strategy_members.append(name)
    if len(strategy_members) != 1:
        raise ValueError(
            "expected exactly one cascade_strategy.json in archive; "
            f"found {len(strategy_members)}"
        )
    return strategy_members[0]


def download(url: str, destination: Path) -> None:
    written = 0
    with urlopen(url, timeout=60) as response, destination.open("wb") as output:
        while chunk := response.read(1024 * 1024):
            output.write(chunk)
            written += len(chunk)
    if written != EXPECTED_SIZE:
        destination.unlink(missing_ok=True)
        raise ValueError(
            f"archive size mismatch: expected {EXPECTED_SIZE}, received {written}"
        )


def provision(output_dir: Path, archive_path: Path | None = None) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    temporary_archive: Path | None = None
    if archive_path is None:
        fd, name = tempfile.mkstemp(prefix="frugalgpt-headlines-", suffix=".zip",
                                    dir=output_dir)
        os.close(fd)
        temporary_archive = Path(name)
        try:
            download(ARCHIVE_URL, temporary_archive)
            archive_path = temporary_archive
        except Exception:
            temporary_archive.unlink(missing_ok=True)
            raise

    try:
        if archive_path.stat().st_size != EXPECTED_SIZE:
            raise ValueError(
                f"{EXPECTED_ARCHIVE} must be exactly {EXPECTED_SIZE} bytes; "
                f"got {archive_path.stat().st_size}"
            )
        with zipfile.ZipFile(archive_path) as archive:
            members = archive.infolist()
            strategy_member = validate_member_names([item.filename for item in members])
            for item in members:
                # ZIP external attributes encode Unix file type in the high 16 bits.
                mode = item.external_attr >> 16
                if mode and (mode & 0o170000) == 0o120000:
                    raise ValueError(f"symbolic links are not accepted: {item.filename!r}")
            corrupt = archive.testzip()
            if corrupt is not None:
                raise ValueError(f"ZIP CRC validation failed at {corrupt!r}")

            relative_strategy = PurePosixPath(strategy_member)
            artifact_relative = relative_strategy.parent
            artifact_dir = output_dir.joinpath(*artifact_relative.parts)
            if artifact_dir.exists():
                raise FileExistsError(
                    f"refusing to overwrite existing artifact directory: {artifact_dir}"
                )
            archive.extractall(output_dir)

        if not (artifact_dir / "cascade_strategy.json").is_file():
            raise ValueError("extracted bundle does not contain cascade_strategy.json")
        return artifact_dir
    finally:
        if temporary_archive is not None:
            temporary_archive.unlink(missing_ok=True)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("strategy"),
                        help="parent directory for the upstream archive layout")
    parser.add_argument("--archive", type=Path,
                        help="use an already downloaded archive instead of downloading it")
    args = parser.parse_args()
    artifact_dir = provision(args.output_dir.resolve(),
                             args.archive.resolve() if args.archive else None)
    print(f"Provisioned native FrugalGPT artifact directory: {artifact_dir}")
    print("Next: run scripts/frugalgpt_native_cascade_smoke.py with this directory.")
    print("Integrity boundary: size + ZIP CRC + safe paths; no upstream SHA-256 was published.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
