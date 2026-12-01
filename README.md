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

See [the architecture](docs/ARCHITECTURE.md) and [the roadmap](ROADMAP.md).

## Current implementation status

The current codebase is an early integration foundation: it has a process boundary and two strategy-specific integrations (FrugalGPT's LLMChain.predict and LLM Routing Engine's router/verifier gates). It does **not yet** implement the product's complete model-cascade runtime: a first-class cascade execution loop, provider-neutral model interface, budgets, traces, and end-to-end evaluation remain roadmap work.

These existing integrations are useful strategy adapters and evidence sources. They are not the harness itself.

## Development

    python scripts/harness.py
    python -m unittest discover -s tests -v

The first product milestone is a working cascade engine using deterministic fake models and a simple built-in policy. This makes orchestration testable before adding live provider integrations.

## Adapter principles

- Model adapters invoke a model and return a normalized result; they do not own cascade control flow.
- Strategy adapters decide or recommend the next action; they do not invoke providers or own the run lifecycle.
- The core engine validates decisions, enforces budgets, records traces, and handles failures.
- Every adapter is replaceable without changing cascade semantics.
- Upstream integrations are optional extensions, not the project's center of gravity.
