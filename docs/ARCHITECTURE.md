# Architecture — Model Cascade Harness

**Product:** a harness that executes multi-model cascades and measures their quality/cost/latency trade-offs.

## Product boundary

The core product is the cascade runtime and evaluation harness. It receives a task, a set of available models, a routing strategy, and execution constraints. It invokes models, evaluates intermediate results, and decides whether to stop, retry, or escalate.

The runtime must work with deterministic fake models and built-in policies without installing any upstream routing project. Provider integrations and upstream strategy integrations are optional adapters around the core.

## Core concepts

### 1. Cascade run

A run is one end-to-end attempt to solve a task. It owns:
- run ID and input;
- selected strategy and model registry;
- execution limits and remaining budgets;
- ordered model-call and decision trace;
- final answer, terminal status, and aggregate usage.

### 2. Model interface

A model adapter performs one inference call. Its normalized result should include:
- model ID and tier;
- output and structured error, if any;
- input/output token usage when available;
- measured duration;
- cost and cost provenance (provider-reported, calculated from token usage, configured estimate, or unknown).

A model adapter must not choose the next model or manage the cascade lifecycle.

### 3. Strategy interface

A strategy receives the task, available model metadata, prior model outputs, verifier/evaluator signals, and remaining budgets. It returns a typed action such as:
- CALL(model_id, reason);
- ACCEPT(output, reason);
- RETRY(model_id, reason);
- ABORT(reason).

A strategy adapter must not invoke providers. The engine validates every action and remains responsible for enforcing limits and executing it.

### 4. Cascade engine

The engine owns the state machine:
1. Validate the request and execution policy.
2. Ask the strategy for the next action.
3. Validate that action against registered models and remaining budgets.
4. Invoke the selected model through its model adapter.
5. Record output, usage, cost, latency, and errors.
6. Run configured verification/evaluation hooks.
7. Return to the strategy or terminate on accept, abort, failure, or limit.
8. Emit a complete trace and aggregate metrics.

The engine, not a strategy adapter, owns retries, escalation, stop conditions, cancellation, budget enforcement, and finalization.

### 5. Evaluator

Online verifier signals may guide a cascade decision. Offline evaluation scores completed runs against reference outcomes. Keep these roles separate: test labels and observed final quality/cost must never leak into live strategy decisions.

## Component layout (target)

- cascade/contract: run request, model result, strategy action, trace, metrics, and error types.
- cascade/engine: deterministic orchestration state machine and budget enforcement.
- cascade/models: model registry and normalized model interface.
- cascade/strategies: built-in baseline policies and strategy protocol.
- cascade/evaluation: datasets, split manifests, metrics, baselines, and reports.
- adapters/models/*: provider/model integrations implementing the model interface.
- adapters/strategies/*: upstream routing integrations implementing the strategy interface.
- tests/: engine state-machine, budget, failure, and deterministic end-to-end tests.
- integration_tests/: optional live provider/upstream integration tests.

The current repository uses adapter_lab as its integration foundation. It can be retained or migrated behind these product-facing boundaries; do not let its current package names dictate the target architecture.

## Required invariants

- A cascade run is reproducible from its input, model registry, strategy/configuration, seed, and execution policy where the underlying models permit it.
- The engine is the only component that invokes model adapters and changes run state.
- Strategy decisions are typed, validated, and recorded with reasons.
- Budgets are enforced centrally before each model call.
- Every call and decision is traceable; failures are explicit, never silently converted to success.
- Costs and latencies include provenance and distinguish measured values from estimates.
- Deterministic fake models make the full lifecycle testable without network access or provider credentials.
- Upstream strategy adapters can be added, replaced, or removed without changing the engine.
- Offline labels are evaluation-only and cannot become decision-time features accidentally.

## Current implementation vs target

Implemented today:
- a generic adapter contract and JSON-over-stdio process bridge;
- conformance and protocol tests;
- a FrugalGPT strategy integration around LLMChain.predict with precomputed responses/scores;
- an LLM Routing Engine strategy integration around native router/verifier gates with precomputed embeddings.

Not implemented yet:
- first-class cascade run/state-machine;
- provider-neutral model invocation interface and model registry;
- built-in baseline cascade strategy;
- centralized cost/latency/call/depth budgets;
- end-to-end trace and run metrics;
- dataset-driven evaluator that runs complete strategies through the same engine.

The current strategy integrations are partial decision components. They do not constitute end-to-end cascades.

## Development sequence

Build the core engine against fake models first. Then add built-in strategies, traces and budget controls. Only after the engine contract is stable should external model providers and upstream routing strategies be connected.
