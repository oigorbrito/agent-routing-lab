# Agent Routing Lab

**Agent Routing Lab is a model-cascade harness.** It executes multi-model inference strategies: start with an economical model, inspect the result, then accept, retry or escalate under explicit constraints.

Adapters are replaceable integration boundaries, not the product. The core runtime owns orchestration, model invocation, budgets, trace and termination; strategy modules preserve their native decision logic.

## Architecture and roadmap

- [Architecture](docs/ARCHITECTURE.md)
- [Assembly harness](docs/HARNESS.md)
- [Cascade engine contract and limits](docs/CASCADE-ENGINE.md)
- [Project roadmap](docs/ROADMAP.md)
- [Phase 2 deployment bootstrap](docs/PHASE2-DEPLOYMENT.md)
- [Empirical module map](docs/EMPIRICAL-MODULE-MAP.md)
- [Frozen module set](docs/MODULE-FREEZE.md)

## Current implementation status

The candidate implementation in [PR #35](https://github.com/oigorbrito/agent-routing-lab/pull/35) completes the Phase 2 training-to-runtime bootstrap:

- RouterBench train/validation-only artifacts were produced, provenance-validated and SHA-256 verified.
- The FrugalGPT native cascade smoke loads the actual trained scorer weights, pinned tokenizer and calibrated strategy through the pinned upstream `LLMCascade.load() -> get_completion()` path.
- The LRE native smoke loads the actual trained `RouterGate` and `VerifierParams`, uses the exact pinned embedding snapshot, and executes inside the generic `CascadeEngine`.
- The four required PR checks (LRE native smoke, LRE integration, FrugalGPT integration and `verify`) passed on the current PR head.

FrugalGPT retains its own native cascade controller as a separate execution path. LRE uses its native router/verifier decisions inside the generic CascadeEngine. Both have been exercised with deterministic synthetic provider/model fixtures; no live provider billing or production traffic claim is implied. See the [Phase 2 deployment guide](docs/PHASE2-DEPLOYMENT.md) for provisioning and runtime wiring.

Phase 3 comparative evaluation remains a separate stage and requires explicit authorization before any held-out/test data is accessed.

## Existing adapter foundation

- Common Python adapter contract and JSON-over-stdio process bridge.
- Reusable adapter conformance utilities.
- Scoped FrugalGPT and LLM Routing Engine integrations with pinned upstream revisions.
- RouterBench corpus preparation is retained for a later phase; it is not a benchmark result.

## Development

See [Harness Assembly](docs/HARNESS.md) for runtime wiring and ownership boundaries. No manual tests, training runs or benchmarks are being initiated as part of this work.

## Adapter principles

- Model adapters invoke a model and return normalized results.
- Strategy adapters expose routing decisions; they do not invoke providers.
- The engine alone owns orchestration, budgets, trace and termination.
- Preserve upstream algorithms, weights, thresholds and semantics.
- Keep upstream integrations optional and independently replaceable.
