# Architecture — Empirical Cascade Assembly

**Product:** an integration runtime composing original modules from independently benchmarked LLM routing projects.

## Product boundary

This is not a new router research project. We select upstream modules by published evidence and connect their original implementations through thin adapters. The integration shell provides shared lifecycle, normalized contracts, traceability, and budget enforcement; it must not replace upstream algorithms with locally invented equivalents.

The native weak-first strategy is scaffolding, not the intended production policy. Published project metrics remain attributed to their original project and protocol until a common local evaluation is explicitly authorized and completed.

## Adapter foundation

Use Haystack's typed Component contract (declared input/output sockets and a common `run()` entry point) as the adapter shape. Do not adopt its pipeline runtime: the local cascade engine remains the orchestrator. Adapters only translate to/from original upstream APIs; they never implement routing or cascade logic. See [the decision and boundaries](ADAPTER-FOUNDATION.md).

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

- `cascade/engine`: minimal orchestration shell; invoke adapters and record state/trace only.
- `adapters/router/`: predictive routing modules (LLM Routing Engine MF router; RouteLLM candidates).
- `adapters/cascade/`: original sequential cascade policy (FrugalGPT LLMChain).
- `adapters/verifier/`: original answer-quality scorer (LLM Routing Engine VerifierGate or FrugalGPT Score; compatible model/artifact bundle only).
- `adapters/cache/`: optional upstream cache (LLM Routing Engine SemanticCache).
- `adapters/models/`: replay/live model backends.
- `provenance/`: upstream repository, commit, source paths, license, artifacts, and benchmark evidence.
- `tests/`: adapter contracts and deterministic orchestration tests; no performance claims.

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

Inventory and pin upstream modules first. Add thin adapters around their real APIs and artifacts. Compose the selected router, cascade policy, verifier, and optional cache through the minimal engine. Only after all selected modules are integrated—and after explicit approval—run a local comparative benchmark.

