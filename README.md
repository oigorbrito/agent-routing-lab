# Agent Routing Lab

**Agent Routing Lab assembles an empirical LLM cascade from original modules in benchmarked projects.** It selects evidence-backed components for routing, cascade policy, verification, and optional caching, then connects them through thin adapters.

We do not reimplement upstream algorithms or treat a project's headline score as proof that every internal module is independently best. Each module retains its source, revision, artifacts, license, benchmark context, and limitations.

## Adapter foundation

Adapter contracts follow [Haystack Components](https://docs.haystack.deepset.ai/docs/custom-components): typed inputs/outputs and a common `run()` interface. We reuse the adapter pattern, not Haystack's pipeline runtime. [Decision and rationale](docs/ADAPTER-FOUNDATION.md).

## Architecture

The core cascade engine is independent of any provider or routing algorithm. Model adapters perform inference. Strategy adapters provide decision logic. The engine orchestrates both and owns the execution lifecycle.

See [the architecture](docs/ARCHITECTURE.md), [the assembly harness](docs/HARNESS.md), [the engine contract and limits](docs/CASCADE-ENGINE.md), [the empirical module map](docs/EMPIRICAL-MODULE-MAP.md), [the frozen module set](docs/MODULE-FREEZE.md), [benchmark preparation](docs/BENCHMARK-PREPARATION.md), [the external benchmark evidence](docs/EXTERNAL-BENCHMARK-EVIDENCE.md), and [the roadmap](ROADMAP.md).

## Current implementation status

The repository now has a first assembly harness in `harness/`. It wires native LLM Routing Engine gates into the generic CascadeEngine and exposes FrugalGPT as a separate native cascade path. Provider functions, embedding functions and trained artifacts are injected; the harness does not train or benchmark. The current phase is harness assembly only. Training follows after the harness boundary is complete.

See [the empirical module map](docs/EMPIRICAL-MODULE-MAP.md). No local performance benchmark is part of the integration phase.

## Development

See [the harness assembly contract](docs/HARNESS.md) for runtime wiring and ownership boundaries. Tests and benchmark execution are separate activities; neither is part of the current harness-assembly step.

## Adapter principles

- Model adapters invoke a model and return a normalized result; they do not own cascade control flow.
- Strategy adapters decide or recommend the next action; they do not invoke providers or own the run lifecycle.
- The core engine validates decisions, enforces budgets, records traces, and handles failures.
- Every adapter is replaceable without changing cascade semantics.
- Upstream integrations are optional extensions, not the project's center of gravity.
