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

## Milestone 3 — Translate external benchmark evidence into harness capabilities (P1)

**Priority: P1 | Purpose: build from published evidence without launching a new benchmark**

The research synthesis is recorded in [External Benchmark Evidence](docs/EXTERNAL-BENCHMARK-EVIDENCE.md). Its results are design inputs, not results produced by this repository.

- [x] Review RouterBench, FrugalGPT, RouteLLM, LLM Routing Engine, and LLMRouterBench evidence and document methodology/limitations.
- [ ] Add a pre-generation routing strategy contract (choose weak or strong before any model call).
- [ ] Add a post-generation verifier contract (score the actual weak answer and accept/escalate).
- [ ] Keep predictive routing and answer verification as separate composable stages.
- [ ] Add baseline policy implementations: always-weak, always-strong, fixed weak-first, and seeded random.
- [ ] Add configuration profiles for model tiers, policy thresholds, call/depth/cost/time budgets; do not copy historical paper thresholds as universal defaults.
- [ ] Preserve provenance for imported research claims and for every runtime cost/latency value.
- [ ] Keep cache support optional and outside the minimum cascade path.

**Acceptance criteria**
- The engine can host predictive routing and verifier-based cascading without changing its orchestration contract.
- Baseline strategies are available as ordinary policies, not special cases in the engine.
- No external benchmark number is represented as a measurement of this repository.

## Milestone 4 — External benchmark compatibility (P2; explicitly deferred)

**Priority: P2 | Purpose: make future replay possible, without running it now**

This milestone is intentionally deferred. No benchmark execution, dataset download, training, or new performance measurement is authorized by the current plan.

- [ ] Define versioned import contracts for RouterBench and LLMRouterBench artifacts.
- [ ] Preserve dataset/task IDs, model-pair identity, split metadata, labels, cost fields, and source hashes.
- [ ] Support recorded-response replay through the same model interface while marking cost and latency as replayed/simulated/unknown.
- [ ] Keep train/validation/test labels unavailable to decision-time strategies.
- [ ] Document a future approval gate before any benchmark execution or training.

**Acceptance criteria**
- External artifacts can be represented without silently changing their meaning or provenance.
- Replay mode cannot be mistaken for live provider execution.
- This milestone remains inactive until explicitly approved.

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

**Rule for prioritization:** choose the next task that closes the earliest unmet acceptance gate above. Use published external benchmark evidence as the current empirical foundation. Do not run benchmarks, download datasets, train routers, or collect new performance measurements unless explicitly approved.

## Definition of done

The runtime harness is delivered when a user can submit a task, select weak/strong models and a policy, set execution budgets, run a complete cascade, and inspect every decision and model call. External benchmark results provide the initial research evidence. Running local benchmark workloads and producing new comparative metrics is a separate optional phase, deferred until explicitly approved. Adapter conformance is supporting evidence only, never the definition of product completion.
