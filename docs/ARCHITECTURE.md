# Architecture — Model Cascade Harness

**Product:** a provider-neutral runtime that executes multi-model cascades and makes every routing decision, model call, budget and termination inspectable.

## Product boundary

The harness is the product. Adapters are replaceable integration boundaries; they must not dictate the architecture or reimplement upstream routing algorithms. The core runtime owns model invocation, orchestration, limits, trace and finalization. Strategy modules decide the next action but never invoke providers.

The runtime must remain usable with deterministic fake models and built-in policies without installing upstream projects or provider SDKs. External integrations are optional.

## Existing integration foundation

The repository retains the language-neutral adapter contract, JSON-over-stdio process bridge and conformance utilities. Scoped FrugalGPT and LLM Routing Engine adapters preserve their native decision semantics.

The process bridge is process isolation, not a security sandbox: adapters execute with the current process user's OS permissions.

## Core runtime

- **Run request:** task, weak/strong model IDs, request metadata and execution limits.
- **Model contract:** one inference call returns normalized output, token usage, duration, cost and cost provenance.
- **Strategy contract:** returns a typed `Call`, `Retry`, `Accept` or `Abort` decision with a reason.
- **Model registry:** maps stable IDs to model implementations.
- **Cascade engine:** validates decisions, invokes models, enforces call/depth/cost/time limits, records ordered events and finalizes the run.
- **Built-in policy:** weak-first execution with an injected verifier signal.
- **Deterministic fake models:** support offline assembly without network calls or credentials.

## Native integration paths

### LLM Routing Engine path

The native RouterGate selects the model tier; the engine invokes the selected model; native VerifierParams evaluates weak-tier answers; the engine accepts or escalates. The embedding function and matching router/verifier artifacts are injected explicitly.

### FrugalGPT path

The native LLMCascade/LLMChain/Score path retains its own sequential chain and stopping behavior. It is a separate execution path and must not be nested inside the generic CascadeEngine or stacked with LRE's independent cascade controller.

## Ownership invariants

- Only the engine invokes model adapters and changes generic run state.
- Strategies return typed decisions and cannot bypass budgets or tracing.
- Model adapters perform inference only; strategy adapters expose native decisions only.
- Upstream algorithms, weights, thresholds and semantics remain unchanged.
- Unknown costs are explicit; estimates and actual charges are distinguished.
- Offline reference labels are not decision-time signals.
- Every terminal run has a status, reason and ordered trace.

## Current implementation status

Implemented in this phase: generic cascade contracts, engine, weak-first policy, deterministic fake model, LRE strategy composition, separate native FrugalGPT adapter, explicit execution-path selection, adapter lifecycle ownership, a unified `HarnessResponse`, native provider-call tracing for FrugalGPT, and the `scripts/run_harness.py` deployment entry point. Provider callables, embeddings and artifacts are injected; no implicit credentials or artifact downloads occur.

Known limits: synchronous elapsed-time limits cannot interrupt an in-flight call; hard cancellation and per-call timeout enforcement are deferred. The LRE path traces engine decisions and model calls. FrugalGPT tracing currently records native provider/model calls but not its internal score/stop decisions; the adapter does not fabricate those events. Live provider clients, dataset evaluation, aggregate quality metrics, persistence, concurrency and operational observability are deferred.

## Delivery order

1. Harness assembly and explicit module/configuration wiring — complete for the initial supported scope.
2. Phase 2 artifact preparation — preparation tooling and train/validation isolation are complete. Audit external trained artifacts first; reuse only with exact task/model/split/embedding provenance. The existing LRE weights are not yet proven compatible with the frozen RouterBench split, and the FrugalGPT HEADLINES bundle is task-specific. The user-selected Jules (Google) schedule is the external execution path for any missing RouterBench-specific artifacts; this repository does not launch training.
3. Comparative benchmark — Phase 3 only, after artifacts and configuration are frozen and the user explicitly authorizes evaluation.

No held-out inference, benchmark execution, metric tuning or benchmark-of-benchmarks is part of Phase 2.
