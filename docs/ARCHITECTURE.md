# Architecture — Model Cascade Harness

**Product:** a harness that executes multi-model cascades and measures quality, cost, and latency trade-offs.

## Product boundary

The core product is the cascade runtime and evaluation harness. It receives a task, available models, a routing strategy, and execution constraints. It invokes models, evaluates intermediate results, and decides whether to stop, retry, or escalate.

The runtime must work with deterministic fake models and built-in policies without installing any upstream routing project. Provider integrations and upstream strategy integrations are optional adapters.

## Existing integration foundation

The repository already contains a separate adapter foundation:

- `adapter_lab.contract`: manifest, request/result structures, and adapter protocol.
- `adapter_lab.process.JsonProcessAdapter`: one-shot JSON-over-stdio subprocess bridge.
- `adapter_lab.conformance`: reusable adapter conformance checks.
- Scoped FrugalGPT and LLM Routing Engine integrations at native decision boundaries.

The process bridge accepts one JSON object on stdin and emits one JSON object on stdout. Diagnostics go to stderr; commands are argv arrays and execute with `shell=False`. Each evaluation runs in a fresh process.

This foundation is implemented, but it is not the cascade runtime. Process isolation is **not** a security sandbox: adapters run with the current process user's OS permissions.

## Core concepts and target architecture

### 1. Cascade run

A run owns its ID and input, selected strategy and model registry, execution limits and remaining budgets, ordered call/decision trace, final answer, terminal status, and aggregate usage.

### 2. Model interface

A model adapter performs one inference call and returns a normalized result containing model ID/tier, output or structured error, token usage when available, measured duration, and cost with provenance. It must not choose the next model or manage the cascade lifecycle.

### 3. Strategy interface

A strategy receives the task, available model metadata, prior outputs, verifier signals, and remaining budgets. It returns a typed action such as `CALL(model_id, reason)`, `ACCEPT(output, reason)`, `RETRY(model_id, reason)`, or `ABORT(reason)`.

A strategy adapter must not invoke providers. The engine validates every action and remains responsible for executing it and enforcing limits.

### 4. Cascade engine

The engine is the sole owner of the state machine:

1. Validate the request and execution policy.
2. Ask the strategy for its next action.
3. Validate that action against registered models and remaining budgets.
4. Invoke the selected model through its model adapter.
5. Record output, usage, cost, latency, and errors.
6. Run configured verification hooks.
7. Continue or terminate on accept, abort, failure, cancellation, or limit.
8. Emit a complete trace and aggregate metrics.

The engine owns retries, escalation, stop conditions, cancellation, budget enforcement, and finalization.

### 5. Evaluator

Online verifier signals may guide a cascade decision. Offline evaluation scores completed runs against reference outcomes. Keep these roles separate: test labels and observed final quality/cost must never leak into live strategy decisions.

## Target component layout

- `cascade/contract`: run request, model result, strategy action, trace, metrics, and error types.
- `cascade/engine`: deterministic orchestration state machine and budget enforcement.
- `cascade/models`: model registry and normalized model interface.
- `cascade/strategies`: built-in baseline policies and strategy protocol.
- `cascade/evaluation`: datasets, split manifests, metrics, baselines, and reports.
- `adapters/models/*`: provider/model integrations.
- `adapters/strategies/*`: upstream routing integrations.
- `tests/*`: engine state-machine, budget, failure, and deterministic end-to-end tests.
- `integration_tests/*`: optional live provider/upstream integration tests.

The current `adapter_lab` package can be retained or migrated behind these product-facing boundaries. Existing package names must not dictate the target architecture.

## Required invariants

- The engine is the only component that invokes model adapters and changes run state.
- Strategy decisions are typed, validated, and recorded with reasons.
- Budgets are enforced centrally before each model call.
- Every call and decision is traceable; failures are explicit.
- Costs and latencies distinguish measured values from estimates and include provenance.
- Deterministic fake models make the full lifecycle testable without network access or provider credentials.
- Upstream strategy adapters can be added, replaced, or removed without changing the engine.
- Offline labels cannot become decision-time features accidentally.
- Upstream algorithms, thresholds, weights, and native semantics are not silently rewritten by adapters.

## Current implementation vs target

Implemented today: generic adapter contract, JSON-over-stdio process bridge, conformance checks, and partial FrugalGPT/LLM Routing Engine decision integrations using precomputed inputs.

Not implemented yet: first-class cascade run/state machine, provider-neutral model invocation and registry, built-in baseline cascade policy, centralized budgets and failure semantics, end-to-end traces/metrics, and dataset evaluator that runs complete strategies through the same engine.

## Development sequence

Build the core engine against fake models first. Then add built-in strategies, budgets, failure handling, and traces. Only after the harness is complete should training/artifact preparation begin; benchmark execution comes after that gate and explicit authorization. Add live providers and upstream policy integrations only after the core contract is stable.
