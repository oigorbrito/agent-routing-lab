# Security Policy

[English](SECURITY.md) | [Português (Brasil)](SECURITY.pt-BR.md)

## Reporting a vulnerability

Do **not** report suspected vulnerabilities in a public issue.

**STATUS: PRIVATE_REPORTING_CHANNEL_NOT_CONFIGURED**

Before the project targets OSPS Level 2 or distributes software to users, configure a private vulnerability-reporting mechanism (e.g., GitHub private vulnerability reporting or a dedicated security contact) and replace this placeholder with the exact procedure.

## Supported versions

**Release status: RELEASED — v0.0.1** (published 2026-12-04, tag `v0.0.1`; see [`docs/RELEASE.md`](docs/RELEASE.md)).

The repository is maintained on a best-effort basis. There is no support commitment, service-level objective, or security-update schedule for v0.0.1 beyond the repository's own issue tracking. See the [release support scope](docs/RELEASE.md#support-scope) and [security update scope](docs/RELEASE.md#security-update-scope).

## Release, scientific status, and production are separate

Publishing a release records a software distribution; it does not establish scientific validity, raise the OSPS maturity target, or indicate production deployment. The project state records OSPS target level 1 and `production_deployed=false` (`policy/project-state.json`). This release makes no claim of scientific validity; the comparative benchmark was not run and the two Phase 2 audit items remain `NOT_VERIFIABLE` (see [`README.md`](README.md#known-limitations) and [`docs/ROADMAP.md`](docs/ROADMAP.md)). The production deployment flag is false; consult [`docs/PRODUCTION-CHECKLIST.md`](docs/PRODUCTION-CHECKLIST.md) for operational gaps.
