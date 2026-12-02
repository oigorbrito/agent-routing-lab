# Agent Routing Lab

**Agent Routing Lab assembles an empirical LLM cascade from original modules in benchmarked projects.** It selects evidence-backed components for routing, cascade policy, verification, and optional caching, then connects them through thin adapters.

We do not reimplement upstream algorithms or treat a project's headline score as proof that every internal module is independently best. Each module retains its source, revision, artifacts, license, benchmark context, and limitations.

## Adapter foundation

Adapter contracts follow [Haystack Components](https://docs.haystack.deepset.ai/docs/custom-components): typed inputs/outputs and a common `run()` interface. We reuse the adapter pattern, not Haystack's pipeline runtime. [Decision and rationale](docs/ADAPTER-FOUNDATION.md).

## Architecture

The core cascade engine is independent of any provider or routing algorithm. Model adapters perform inference. Strategy adapters provide decision logic. The engine orchestrates both and owns the execution lifecycle.

See [the architecture](docs/ARCHITECTURE.md), [the engine contract and limits](docs/CASCADE-ENGINE.md), [the empirical module map](docs/EMPIRICAL-MODULE-MAP.md), [the frozen module set](docs/MODULE-FREEZE.md), [benchmark preparation and leakage gates](docs/BENCHMARK-PREPARATION.md), [the external benchmark evidence](docs/EXTERNAL-BENCHMARK-EVIDENCE.md), and [the roadmap](ROADMAP.md).

## Current implementation status

The repository has an initial orchestration prototype and adapter experiments. The native weak-first policy is scaffolding, not the intended production algorithm. Next: complete upstream module inventory, select per-role candidates from published evidence, pin source revisions, and integrate original modules through thin adapters.

See [the empirical module map](docs/EMPIRICAL-MODULE-MAP.md). No local performance benchmark is part of the integration phase.

## Development

    python scripts/harness.py
    python -m unittest discover -s tests -v

The first runnable cascade is covered by the deterministic engine tests. Run the full verification commands above; the GitHub Actions workflow also runs the adapter integration gates separately.

## Adapter principles

- Model adapters invoke a model and return a normalized result; they do not own cascade control flow.
- Strategy adapters decide or recommend the next action; they do not invoke providers or own the run lifecycle.
- The core engine validates decisions, enforces budgets, records traces, and handles failures.
- Every adapter is replaceable without changing cascade semantics.
- Upstream integrations are optional extensions, not the project's center of gravity.
