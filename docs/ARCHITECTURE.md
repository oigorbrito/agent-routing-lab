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

Implemented in the native core:
- cascade/contracts.py: immutable run, model response, action, decision context, trace, and result contracts;
- cascade/engine.py: one execution loop that validates policy actions, invokes models, enforces call/depth/cost/time budgets, and finalizes runs;
- cascade/strategies.py: weak-first policy with verifier-driven accept/escalate/abort behavior;
- cascade/testing.py: deterministic offline FakeModel;
- tests/test_cascade_engine.py: end-to-end coverage for weak acceptance, escalation, retry, budget stops, invalid routing, and provider failure.

Still outstanding:
- provider implementations for live model APIs;
- hard per-call timeout and cancellation of in-flight model calls (the current elapsed-time budget is checked before and after synchronous calls; it cannot interrupt a blocking call);
- a richer policy/verifier API and additional built-in baselines;
- dataset schema, offline evaluator, aggregate metrics, and leakage controls;
- RouterBench import, split manifests, and end-to-end held-out benchmark;
- CLI/API, persistence, concurrency, and operational observability.

The original adapter integrations remain separate. The native cascade package does not import either upstream project.

## Budget and trace semantics

- Call count increments for every model invocation, including retries.
- Cascade depth increments when moving to a different model tier; retrying the same model stays at the same depth.
- A configured cost budget requires a per-model cost estimate. If no estimate exists, the engine refuses the call rather than silently running without a bound.
- Actual returned cost is recorded and charged. If actual cost is unknown or exceeds the budget, the run terminates as budget-exhausted after that call; estimates cannot guarantee an exact provider charge.
- Elapsed-time limits are best-effort for synchronous models. They stop subsequent calls and flag an overrun after a call returns, but cannot preempt an in-flight provider request.
- Every run emits an ordered trace, including failed and budget-exhausted runs. Model output is included in traces, so callers must apply appropriate data-retention and redaction controls before persisting them.

## Development sequence

Build and validate the native engine against deterministic fake models first. Then add robust cancellation/timeouts, the offline evaluator, and benchmark reproducibility. Only after those gates should live providers and external routing policies be connected.
