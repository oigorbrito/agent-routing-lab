# Roadmap — Model Cascade Harness

## North star

Deliver a working, measurable model-cascade harness. A user submits a task, the harness calls an economical model first, evaluates the intermediate result, and then accepts, retries, or escalates to a stronger model under explicit constraints. Every run must be inspectable and comparable.

**The runtime and its empirical evaluation are the product. Integrations are supporting infrastructure.** Work is not considered a milestone merely because an adapter, protocol, or upstream library works in isolation.

## Product acceptance test

The project is not considered an operational cascade harness until this single workflow works end to end:

1. Submit a task and choose a weak/strong model pair.
2. Select a routing policy and configure call, depth, cost, and time limits.
3. Execute the weak model.
4. Evaluate its result using decision-time signals.
5. Accept it or invoke retry/escalation according to the policy.
6. Return a final result with a complete ordered trace.
7. Score the result and report quality, cost, latency, calls, and escalation.
8. Re-run the same task/configuration and reproduce the run where model determinism permits.

All built-in and external strategies must use this same execution path and accounting.

## Current baseline

The repository now contains its first native offline cascade vertical slice. GitHub Actions run [#151](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46771609720) passed all three jobs, including the full repository test suite.

- [x] Generic adapter protocol and JSON-over-stdio process bridge.
- [x] Adapter conformance and protocol tests.
- [x] Partial FrugalGPT integration at its LLMChain decision boundary using precomputed responses/scores.
- [x] Partial LLM Routing Engine integration at router/verifier decision boundaries using precomputed artifacts.
- [x] Native run/model/action/trace/result contracts.
- [x] Cascade engine with weak-first execution, verifier-driven acceptance/escalation, and deterministic FakeModel.
- [x] Central call/depth/cost/elapsed-time checks and ordered run traces.
- [x] Initial end-to-end tests for acceptance, escalation, retry, budget stops, invalid routing, and model failure.
- [ ] Hard cancellation and per-call timeout for in-flight model requests.
- [ ] Dataset evaluator that executes complete cascades and produces aggregate metrics.
- [ ] RouterBench results produced through the common runtime.

The existing FrugalGPT and LLM Routing Engine work still does not execute complete cascades. The new native engine is independent of both integrations.

---

## Milestone 0 — Establish a reliable development gate

**Priority: P0 | Purpose: make every subsequent runtime change verifiable**

- [ ] Make the default test command reliable and document the supported Python/runtime environment.
- [ ] Ensure CI installs all required dependencies from declared project requirements.
- [ ] Separate fast deterministic unit tests from optional integration/benchmark jobs.
- [ ] Define a required CI gate for formatting/linting (if configured), unit tests, and type/static checks (if configured).
- [ ] Record the exact commands used locally and in CI.

**Acceptance criteria**
- A clean checkout can install dependencies and run the required test suite.
- CI failures identify the failing gate and are reproducible locally.
- External credentials and network access are not required for the default test suite.

## Milestone 1 — Build the smallest complete cascade (P0)

**Priority: P0 | Purpose: prove the product's central behavior before adding providers**

Implement one vertical slice using deterministic fake models.

- [x] Define the run request: task, model tiers, execution limits, and metadata (seed remains future reproducibility work).
- [x] Define the normalized model call/result contract, including output, usage, duration, cost/provenance, and structured errors at the model boundary.
- [x] Define typed policy decisions: call a model, accept, retry, or abort, with a reason.
- [x] Implement a model registry and deterministic fake weak/strong models.
- [x] Implement the cascade engine as the sole owner of model invocation and run-state transitions.
- [x] Implement a built-in weak-first policy with a deterministic verifier signal.
- [x] Support weak acceptance and weak rejection followed by strong-model escalation.
- [x] Define explicit terminal states and behavior for invalid decisions and model errors.

**Acceptance criteria**
- [x] A single test runs a complete weak-to-strong cascade offline.
- [x] Tests assert call order, final answer, decisions, and terminal state.
- [x] The core workflow does not import or require upstream routing projects or provider SDKs.
- [x] GitHub Actions passes with the new engine tests on this branch (run #151: 34 unit tests and all three jobs passed).

## Milestone 2 — Make execution bounded and inspectable (P0)

**Priority: P0 | Purpose: prevent runaway cascades and explain every run**

- [x] Enforce maximum model calls and cascade depth centrally before each call.
- [x] Enforce estimated/actual cost accounting and elapsed-time checks; fail closed when a configured cost budget cannot be estimated.
- [ ] Add hard per-call timeout and cancellation for in-flight calls; the current synchronous elapsed-time limit is best-effort only.
- [x] Support explicit retry decisions, aborts, and model failure outcomes.
- [x] Record an ordered event trace for decisions, calls, failures, budget stops, and termination.
- [x] Include per-call usage/cost/latency and aggregate run cost with provenance.
- [x] Add tests for call/depth/cost limits and key failure/termination paths.

**Acceptance criteria**
- No strategy can bypass engine-owned limits or invoke a model directly.
- Every run, including failed and budget-exhausted runs, produces a valid final status and trace.
- Accounting tests prove that calls rejected by a budget are not executed or charged.

## Milestone 3 — Add a common evaluation system (P1)

**Priority: P1 | Purpose: compare cascade behavior rather than isolated components**

- [ ] Define a versioned task/dataset schema and immutable task identifiers.
- [ ] Separate decision-time signals from evaluator-only reference labels.
- [ ] Implement an evaluator that runs every policy through the same cascade engine.
- [ ] Add baseline policies: always-weak, always-strong, weak-first with fixed verifier threshold, and random (seeded).
- [ ] Measure task quality, cost/task, latency/task, calls/task, escalation rate, failure rate, and budget-exhaustion rate.
- [ ] Report quality/cost trade-offs, Pareto frontier, and uncertainty intervals where sample size permits.
- [ ] Persist dataset/configuration hashes, model revisions, seeds, environment metadata, and raw traces.
- [ ] Add leakage tests proving reference outcomes cannot affect live policy decisions.

**Acceptance criteria**
- Policies are compared on identical tasks, model choices, budgets, and accounting rules.
- Results can be regenerated from versioned inputs and configuration.
- Reports distinguish measured values from estimates or replayed dataset values.

## Milestone 4 — Run RouterBench through the harness (P1)

**Priority: P1 | Purpose: produce the first defensible empirical benchmark**

RouterBench is a benchmark workload, not the runtime architecture. Its data and artifacts must enter through the evaluator while all policies execute through the same engine.

- [ ] Inspect RouterBench schema and select tasks/fields appropriate to the chosen weak/strong model pair.
- [ ] Verify provenance and availability of candidate outputs, quality labels, token/cost data, and task IDs.
- [ ] Implement a versioned importer and leakage-safe train/validation/test manifests.
- [ ] Train or load calibration artifacts only from permitted training data; calibrate on validation and freeze before test.
- [ ] Execute complete cascades on held-out tasks through the common engine.
- [ ] Compare built-in baselines and eligible research policies on the exact same test set.
- [ ] Report quality, cost, latency, calls, escalation, failures, budget exhaustion, and Pareto frontier.
- [ ] Label recorded/replayed costs and latencies separately from live measured provider values.

**Acceptance criteria**
- Benchmark results represent end-to-end cascade runs, not adapter conformance or upstream-only routing scores.
- Every policy uses the same task set, model pair, limits, and evaluator.
- The report includes enough provenance to reproduce the experiment and inspect individual traces.

## Milestone 5 — Connect live models and external policies (P1, after the core)

**Priority: P1 | Purpose: extend a proven runtime without changing its semantics**

- [ ] Add at least one real model provider behind the normalized model interface.
- [ ] Normalize provider usage, pricing, latency, timeouts, rate limits, and errors.
- [ ] Keep credentials out of source, fixtures, traces, and CI logs.
- [ ] Integrate FrugalGPT only as a policy that returns typed engine decisions.
- [ ] Integrate LLM Routing Engine only as a policy that returns typed engine decisions.
- [ ] Ensure upstream components cannot invoke models or own retries, budgets, or run state.
- [ ] Compare external policies against built-in baselines using the common evaluator.

**Acceptance criteria**
- At least one live-model cascade completes through the same engine used by fake models.
- Removing either upstream integration does not affect core runtime or baseline evaluation.
- External policies cannot bypass tracing, budget enforcement, or evaluator controls.

## Milestone 6 — Make the harness usable and operable (P2)

- [ ] Provide a stable CLI/API for configuring and executing runs.
- [ ] Export JSONL traces and machine-readable aggregate reports.
- [ ] Add optional run/result persistence.
- [ ] Add concurrency controls, rate limiting, and safe cancellation.
- [ ] Add vendor-neutral observability hooks.
- [ ] Version public contracts and document compatibility guarantees.

**Acceptance criteria**
- A user can configure, run, inspect, and compare cascades without editing internal code.
- Operational features do not change core decision or accounting semantics.

---

## Explicit non-goals

- Building an adapter-learning project or treating adapter count as progress.
- Reproducing every upstream framework feature before a working native cascade exists.
- Comparing routing algorithms using incompatible datasets, model pairs, budgets, or metrics.
- Calling isolated adapter tests, mocked upstream gates, or a successful CI job an end-to-end benchmark.
- Adding provider integrations before the fake-model cascade and its invariants are tested.

## Execution order

| Order | Deliverable | Gate |
|---|---|---|
| 1 | Reliable CI and deterministic test baseline | Clean checkout passes required tests |
| 2 | Minimal weak-first/strong-fallback cascade | Offline end-to-end test passes |
| 3 | Budgets, failures, cancellation, and traces | Invariant and boundary tests pass |
| 4 | Common evaluator and baseline policies | Same tasks/configs produce comparable reports |
| 5 | RouterBench end-to-end experiment | Held-out benchmark is reproducible |
| 6 | Live model and external policy integrations | All integrations use the common runtime |
| 7 | CLI, persistence, concurrency, observability | Usable operational workflow |

**Rule for prioritization:** choose the next task that closes the earliest unmet acceptance gate above. Do not prioritize work merely because an upstream adapter or integration is available.

## Definition of done

The harness is delivered when a user can submit a task, select weak/strong models and a policy, set execution budgets, run a complete cascade, inspect every decision and model call, and obtain reproducible quality/cost/latency metrics. RouterBench must exercise that same runtime on held-out data. Adapter conformance is supporting evidence only, never the definition of product completion.
