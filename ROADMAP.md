# Roadmap — Model Cascade Harness

## Product objective

Build a reliable harness for executing, controlling, tracing, and evaluating cascades of language models. A cascade starts with a low-cost/low-latency model and can accept its answer, retry, or escalate to a stronger model based on a strategy and explicit constraints.

**The product is the cascade runtime and evaluation system. Adapters are replaceable integration points, not the project objective.**

## Product definition and boundaries

The harness owns:
- the end-to-end cascade state machine;
- model registry and normalized model invocation contract;
- strategy contract and built-in baseline strategies;
- verification hooks and stop/escalation decisions;
- budgets for cost, latency, calls, and cascade depth;
- retries, fallback, cancellation, and error semantics;
- complete per-run traces and aggregate metrics;
- offline datasets, baselines, and evaluation reports.

Two adapter categories must remain distinct:
- **Model adapters:** invoke one model and report output, usage, duration, and cost provenance.
- **Strategy adapters:** decide the next action using request/context/history/signals/budgets. They never invoke models or own orchestration.

The cascade engine is the only owner of execution control flow.

## Current state — honest baseline

- [x] Generic adapter protocol and JSON-over-stdio process bridge.
- [x] Adapter conformance and protocol tests.
- [x] FrugalGPT strategy integration at the native LLMChain.predict decision boundary (precomputed responses/scores).
- [x] LLM Routing Engine strategy integration at native router/verifier gates (precomputed embeddings and pinned artifacts).
- [x] Documentation of integration limits and upstream revisions.
- [ ] First-class cascade runtime and state machine.
- [ ] Provider-neutral model interface and registry.
- [ ] Built-in baseline strategy and verifier hook.
- [ ] Central budget enforcement and full execution trace.
- [ ] End-to-end dataset evaluation through the same cascade engine.

The two existing upstream integrations are not end-to-end cascades: they do not own model invocation, complete training pipelines, or the run lifecycle.

## Phase 1 — Define the cascade domain and contracts (P0)

**Goal:** specify the product around a run, not around an adapter.

- [ ] Define CascadeRunRequest: task/input, model tiers, strategy, execution policy, metadata, and deterministic seed.
- [ ] Define ModelRequest and ModelResult: model ID, messages/input, output, usage, duration, cost, cost provenance, and errors.
- [ ] Define typed strategy actions: CALL, ACCEPT, RETRY, and ABORT, including a machine-readable reason.
- [ ] Define run states and terminal statuses: pending, running, completed, rejected, budget-exhausted, failed, and cancelled.
- [ ] Define trace events for every decision, model call, verifier result, retry, escalation, and termination.
- [ ] Define budget dimensions: max calls, max depth, max cost, max elapsed time, and optional per-model limits.
- [ ] Define the separation between decision-time signals and offline evaluation labels.

**Exit criteria**
- Contracts express a complete run without referring to FrugalGPT, LLM Routing Engine, or any specific provider.
- Invalid actions and budget overruns have deterministic semantics.
- Contract tests cover serialization and validation.

## Phase 2 — Implement the core cascade engine (P0)

**Goal:** make one complete cascade work locally with no external services.

- [ ] Implement the model registry and model invocation protocol.
- [ ] Implement the orchestration state machine; only the engine invokes models and mutates run state.
- [ ] Implement central budget checks before each call.
- [ ] Implement stop, retry, escalation, fallback, cancellation, and failure handling.
- [ ] Implement deterministic fake models with configurable outputs, usage, latency, and failures.
- [ ] Implement a built-in simple policy (for example, weak-first then escalate when a verifier rejects).
- [ ] Emit a complete ordered trace for every run.
- [ ] Add end-to-end tests for weak accepted, weak rejected then strong accepted, retry, provider error, timeout, cancellation, and each budget limit.

**Exit criteria**
- A complete two-model cascade runs using only fake models.
- Tests prove correct model-call order, terminal state, budget accounting, and trace contents.
- No strategy or adapter can bypass engine enforcement.

## Phase 3 — Metrics, evaluation, and reproducibility (P1)

**Goal:** measure complete cascades rather than isolated routing functions.

- [ ] Define a versioned dataset schema with immutable task IDs, candidate/model outputs, reference outcomes, and cost provenance.
- [ ] Create deterministic train/validation/test manifests where training/calibration is required.
- [ ] Implement offline evaluator that replays the same tasks through the same engine for every strategy.
- [ ] Measure quality, total cost per task, latency, model-call count, escalation rate, failure rate, and budget-exhaustion rate.
- [ ] Include always-weak, always-strong, fixed-threshold, random, and oracle upper-bound baselines.
- [ ] Calculate quality/cost Pareto frontiers and uncertainty intervals.
- [ ] Enforce no-leakage: observed test labels/costs are evaluator-only, never strategy inputs.
- [ ] Preserve raw traces, dataset hashes, strategy configs, model revisions, and environment metadata.

**Exit criteria**
- Strategies are compared on identical task IDs and under identical model/budget settings.
- Evaluator tests prove outcome labels cannot influence decision actions.
- Results can be reconstructed from stored traces and manifests.

## Phase 4 — Integrate real models and strategy adapters (P1)

**Goal:** connect external components to the working cascade runtime.

### Model integrations
- [ ] Add one provider-neutral local/fake model implementation as the reference.
- [ ] Add real model-provider adapters behind the Model interface.
- [ ] Normalize token usage, cost, latency, rate limits, timeout, and provider errors.
- [ ] Keep credentials outside repository files and logs.

### Strategy integrations
- [ ] Wrap FrugalGPT as a strategy that maps run context to engine actions; document unsupported upstream behavior.
- [ ] Wrap LLM Routing Engine as a strategy that maps router/verifier output to engine actions.
- [ ] Translate upstream decisions into typed engine actions; do not let upstream modules execute model calls.
- [ ] Compare built-in and upstream strategies through the same engine and evaluator.
- [ ] Add further routing algorithms only when they contribute a distinct, testable cascade policy.

**Exit criteria**
- At least one complete cascade uses a real model adapter end-to-end.
- Every strategy runs through the same engine, model registry, budgets, tracing, and evaluator.
- Removing any upstream strategy adapter does not break the core product.

## Phase 5 — RouterBench and empirical benchmark (P1)

**Goal:** produce defensible measurements for cascade strategies.

- [ ] Inspect and select the RouterBench tasks/fields that support the chosen weak/strong model pair and evaluation metric.
- [ ] Verify availability and provenance of both candidate outputs, quality outcomes, token/cost data, and task identifiers.
- [ ] Build a versioned dataset importer and leakage-safe split manifest.
- [ ] Train or load strategy-specific artifacts only from permitted training data.
- [ ] Calibrate thresholds on validation; freeze configurations before test.
- [ ] Execute full cascades through the core engine on held-out tasks.
- [ ] Report quality, cost, latency, calls, escalation, failures, and Pareto frontier with uncertainty.
- [ ] Distinguish recorded/replayed costs and latencies from live measured provider values.

**Exit criteria**
- Benchmark measures end-to-end cascade behavior, not only adapter calls or upstream-reported metrics.
- All strategies share the same test tasks, model pair, execution limits, and accounting rules.
- Artifacts and traces make results reproducible.

## Phase 6 — Usability, operations, and extension (P2)

- [ ] Provide a single CLI/API to configure and execute a cascade.
- [ ] Add JSONL trace export and machine-readable aggregate reports.
- [ ] Add optional persistence for runs and benchmark results.
- [ ] Add concurrency controls, rate limiting, and safe cancellation.
- [ ] Add observability hooks without coupling the engine to one telemetry vendor.
- [ ] Document how to implement a model adapter versus a strategy adapter.
- [ ] Define compatibility/versioning policy for core contracts.

## Priority order

| Priority | Deliverable | Why it comes first |
|---|---|---|
| P0 | Cascade contracts and state machine | Defines the actual product |
| P0 | Fake models and end-to-end cascade | Proves orchestration independently of providers |
| P0 | Central budgets, stop/escalation, trace | Makes runs safe and inspectable |
| P1 | Offline evaluator and baselines | Makes strategy comparisons meaningful |
| P1 | Real model adapter | Enables real inference through the harness |
| P1 | FrugalGPT and LRE strategy adapters | Adds alternative decision policies to the same runtime |
| P1 | RouterBench end-to-end benchmark | Supplies empirical evidence |
| P2 | CLI, persistence, concurrency, observability | Makes the harness practical to operate |

## Definition of done for the product

The project is a model-cascade harness only when a user can submit one task, select a weak/strong model pair and a strategy, set budgets, run a complete cascade, inspect every decision/model call, and retrieve final quality/cost/latency metrics — with the same lifecycle working across built-in and external strategies.

A passing adapter test alone is never a product milestone.
