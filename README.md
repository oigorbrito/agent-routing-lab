# Agent Routing Lab

**Agent Routing Lab is a model-cascade harness.** Its purpose is to execute and evaluate multi-model inference strategies: start with an economical model, inspect the result, and decide whether to accept it, retry, or escalate to a stronger model under explicit quality, cost, latency, and budget constraints.

Adapters are implementation details at the boundary. They connect model providers and routing strategies to the harness; they are not the product and must not define its architecture.

## Product responsibilities

The harness owns:

- Cascade orchestration: model invocation order, transitions, retries, stop conditions, and escalation.
- A normalized model interface for invoking models and collecting outputs, usage, latency, and cost.
- A strategy interface for deciding the next action from the request, prior outputs, verifier signals, and remaining budgets.
- Execution policies: maximum calls/depth, cost and latency budgets, fallback behavior, and cancellation.
- End-to-end traces explaining every model call and routing decision.
- Offline evaluation and live-run metrics for quality, cost, latency, and escalation behavior.

## Architecture

The core cascade engine is independent of any provider or routing algorithm. Model adapters perform inference. Strategy adapters provide decision logic. The engine orchestrates both and owns the execution lifecycle.

See [the architecture](docs/ARCHITECTURE.md), [the engine contract and limits](docs/CASCADE-ENGINE.md), [the external benchmark evidence](docs/EXTERNAL-BENCHMARK-EVIDENCE.md), and [the roadmap](ROADMAP.md).

## Current implementation status

The first native cascade vertical slice now exists in the cascade package:

- Provider-neutral run, model-response, strategy-action, trace, and result contracts.
- A CascadeEngine that owns model invocation, state transitions, budget checks, and finalization.
- A weak-first built-in policy with verifier-driven acceptance or escalation.
- Deterministic FakeModel fixtures that run without network access or provider credentials.
- End-to-end tests for acceptance, escalation, retry, call/depth/cost limits, invalid routing, and provider failure.

This is an offline core-runtime milestone, not the finished harness. Live model providers, hard cancellation/timeouts, a dataset evaluator, reproducible RouterBench execution, and end-to-end quality/cost/latency reports remain outstanding. FrugalGPT and LLM Routing Engine remain optional strategy integrations; they are not required by the core package.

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
