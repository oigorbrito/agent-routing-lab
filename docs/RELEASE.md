# Release

**Status:** version 0.0.1 is prepared. Publication requires the explicit decisions listed in [V1-RELEASE-CHECKLIST.md](V1-RELEASE-CHECKLIST.md).

## Basic user guidance

See the [README](../README.md): installation, offline quick start, live configuration, reading results, and limitations.

## Defect reporting

Report defects through the repository's issue tracker. For a vulnerability, follow [SECURITY.md](../SECURITY.md) and do not post credentials, provider keys, or private data in an issue.

## Changelog

See [CHANGELOG.md](../CHANGELOG.md).

## Support scope

The repository is maintained on a best-effort basis. This release gives no support commitment, no service-level objective, and no security-update schedule beyond the repository's own tracking.

## Security update scope

No security-update commitment is made for 0.0.1 beyond the repository's tracking of reports.

## Dependency selection and tracking

The core package has no third-party runtime dependencies. Optional extras are listed in `pyproject.toml`. Referenced components and their licenses are listed in [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md).

## Release integrity and authenticity

Each release publishes `MANIFEST.json` and `SHA256SUMS` for the wheel and the source distribution. Verify with `sha256sum -c SHA256SUMS`. The manifest records the source commit from which the files were built. Build procedure and reproducibility notes are in [RELEASE-ARTIFACTS.md](RELEASE-ARTIFACTS.md).

## SBOM

No SBOM is published for 0.0.1. The package has no bundled third-party code, and its dependencies are listed in `pyproject.toml` and [THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md).
