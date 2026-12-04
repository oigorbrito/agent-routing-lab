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

The repository now contains a first assembly harness: a generic CascadeEngine with a weak-first policy and deterministic fake models, a native LLM Routing Engine path, and a separate native FrugalGPT cascade path. Provider functions, embeddings and trained artifacts are injected explicitly.

This is the harness-assembly phase. It does not perform training, dataset calibration or comparative benchmarking. The FrugalGPT and LRE integrations remain separate execution paths; their independent cascade controllers are not stacked.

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
