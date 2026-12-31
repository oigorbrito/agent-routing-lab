# Changelog

## 0.0.1 — 2026-12-04

First release. Operational harness, with limitations documented in the README.

### Added
- Model-cascade engine with an ordered trace and a closed terminal-status vocabulary.
- Provider-neutral OpenAI-compatible Chat Completions HTTP adapter (standard library only).
- Guard with per-model and aggregate call and cost ceilings (`BudgetLedger`), fail-closed live configuration, and an operator factory with external, credential-free configuration.
- Native paths for the LLM Routing Engine and FrugalGPT, pinned to upstream commits, with offline smoke tests.
- Explicit, recorded model substitution for operational smoke runs.
- Command-line entry point `scripts/run_harness.py`.
- Offline example, governed memory prototype (opt-in), observability with redacted traces.
- Apache License 2.0, notices for referenced components, and a release manifest script.

### Known limitations
- The trained artifacts were calibrated on models that are unavailable from their providers. No scientific validity is claimed. See the README.
- The Phase 2 audit has two `NOT_VERIFIABLE` items, which are not promoted.
- The live run in the record used a substitute model pair as an operational smoke test. Its billed cost is not reconciled.
