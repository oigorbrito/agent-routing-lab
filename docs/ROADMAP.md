# Roadmap — Modular LLM Cascade Harness

## North star

Build one provider-agnostic harness that can assemble and run model cascades from original modules taken from established projects. The product is the **cascade harness**. Adapters are only the thin integration boundary; they are not the product or a separate framework to optimize.

Keep upstream algorithms, weights, thresholds, configuration and decision semantics intact. The harness owns module registration, dependency wiring, normalized invocation, execution lifecycle, budgets, traces and termination where that lifecycle is not already owned by a native upstream cascade.

## Selected project modules and their roles

| Project | Native module(s) selected | Role in the system | Integration status / constraint |
|---|---|---|---|
| **LLM Routing Engine** | `gateway.router.RouterGate`; `gateway.verifier.VerifierGate` / `routing.verifier.VerifierParams` | Predictive pre-generation routing and post-generation weak-answer verification | Primary native decision modules. Preserve matching artifacts, embedding model and thresholds. Integrated through the strategy adapter into the generic engine. |
| **FrugalGPT** | `src/FrugalGPT/llmcascade.py` (`LLMCascade`); `src/FrugalGPT/llmchain.py` (`LLMChain`); `src/FrugalGPT/scoring.py` (`Score`) | Native sequential cascade, score gates and cost/quality chain policy | Native adapter exists and the official HEADLINES scorer artifact was loaded. FrugalGPT owns its cascade decision boundary; keep it as a separate native execution policy, not nested inside the LRE controller path. |
| **RouteLLM** | Family-specific routers in `routellm/controller.py` and `routellm/routers/` | Alternative pre-generation router | Deferred challenger. No runtime adapter selected yet; family-specific checkpoints and dependency bootstrap must be treated separately. Do not wrap the whole Controller as if every router family were interchangeable. |
| **RouterBench** | Dataset, recorded model outcomes and replay/evaluation conventions | Common workload and recorded outcomes for the later training/evaluation phase | Data/evidence source, not a runtime agent or routing module. The local corpus was provisioned; the current experiment script generates a run-local split manifest, which still must be frozen and reviewed before Phase 2 training. |
| **LLMRouterBench** | Baselines and comparative evaluation methodology | External evidence for candidate selection and later comparison design | Evidence source only; not a runtime module. |
| **Haystack Components** | Typed component contract and integration conventions | Adapter-contract design reference | Reuse the pattern only. Haystack Pipeline is not a runtime dependency. |

Detailed source paths, pins, evidence and caveats: [Empirical Module Map](docs/EMPIRICAL-MODULE-MAP.md). Exact integrated boundaries and upstream commits: [Module Freeze](docs/MODULE-FREEZE.md).

## Runtime composition

There are two native execution paths. They must remain distinct unless a later design explicitly proves a safe composition boundary.

### Path A — primary generic harness path

`LLM Routing Engine RouterGate → selected model invocation → LLM Routing Engine VerifierGate for weak answers → accept or escalate through CascadeEngine`

- RouterGate chooses the model tier before generation.
- The model adapter invokes the selected provider/model and normalizes the response.
- VerifierGate evaluates a weak-tier answer using its matching embedding and trained artifacts.
- The generic CascadeEngine owns the request lifecycle, budgets, trace, retries/failure handling and termination.
- The strategy adapter translates between the engine contract and the native LRE API. It does not replace the router or verifier algorithm.

### Path B — native FrugalGPT alternative

`FrugalGPT LLMCascade / LLMChain → native Score gates → native chain continuation or termination`

- Keep FrugalGPT's native scorer, chain strategy, thresholds and stopping logic.
- The FrugalGPT adapter translates requests/provider calls/results only.
- Do not place LLMCascade inside CascadeEngine or stack its accept/escalate logic with LRE's verifier without a deliberately designed, separately justified composition.

### Adapter architecture

Use one stable contract across integrations (see [Adapter Contract](docs/ADAPTER-CONTRACT.md)):

1. **Model adapters:** provider/model invocation only; return normalized response, usage, duration and metadata.
2. **Strategy adapters:** expose native routing, verification or policy decisions; do not invoke providers or own the global run lifecycle.
3. **Native-cascade adapters:** delegate to a native cascade such as FrugalGPT when that project already owns sequencing and stopping.
4. **Harness/runtime:** registers modules, injects dependencies and artifacts, chooses an execution path, passes normalized requests, collects traces and closes adapter-owned resources.
5. **Provider and artifact configuration:** explicit injection. No silent SDK bootstrap, credential discovery, artifact downloads or invented capabilities.

Each adapter manifest records stable adapter ID, upstream repository/module, exact commit, protocol version and only the capabilities actually exposed. Thin adapters may translate types, isolate dependencies and manage lifecycle; they must not port, rewrite or substitute upstream algorithms.

## Delivery sequence — fixed order

### Phase 1 — assemble the harness (COMPLETE FOR INITIAL SCOPE)

**Goal:** finish the executable assembly shell and its module boundaries. No training and no benchmark work in this phase.

- [x] Freeze the initial module choices and record upstream pins and boundaries.
- [x] Establish the common adapter contract and generic CascadeEngine.
- [x] Implement the native LRE strategy/adapter path in the generic engine.
- [x] Implement the FrugalGPT native cascade adapter as a separate execution path.
- [x] Add the first `harness/` assembly entry point and document dependency injection.
- [x] Finish wiring the module registry and configuration so execution paths are selected explicitly.
- [x] Complete the provider/model adapter boundary and explicit lifecycle ownership.
- [x] Make the harness assembly configuration describe both native paths, their required artifacts, embeddings and capabilities.
- [x] Add a unified request/response envelope and runnable deployment entry point; preserve trace-scope metadata across native paths.
- [ ] Deferred observability follow-up: expose FrugalGPT native score/stop decisions in its trace only if the pinned upstream API can provide them without changing decision semantics; current trace records model calls only. This is not an assembly exit blocker.
- [x] Record any remaining unsupported modules as deferred; do not add them just to fill a slot.

**Exit:** the harness can be configured to assemble either supported native execution path, with clear ownership and no hidden initialization. This is an assembly milestone, not a performance or quality claim.

### Phase 2 — training and artifact preparation (AFTER HARNESS)

**Goal:** produce the task/model-pool-specific artifacts required by the selected native modules.

- Regenerate LRE router and verifier artifacts using the agreed training partition and the exact pinned embedding model.
- Train FrugalGPT Score models on training rows only; preserve the native Score interface.
- Calibrate native policy thresholds/chain configuration on validation data only.
- Store artifact provenance: source commits, model IDs, embedding/scorer versions, training row manifest, configuration and hashes.
- Keep test outcomes isolated from training and calibration.
- Inject the resulting artifacts into the harness configuration without changing upstream algorithms.

**Exit:** every selected module can be initialized from explicit, reproducible artifacts and the harness configuration points to those artifacts. No comparative benchmark is implied by successful training.

### Phase 3 — comparative benchmark (LAST; requires explicit authorization)

- Only begin after harness assembly and training are complete.
- Use the immutable held-out test rows and common cost/quality accounting.
- Compare the assembled LRE path, native FrugalGPT path and agreed baselines on identical inputs.
- Preserve traces and provenance; attribute component effects only when supported by controlled comparisons.
- Do not run a benchmark-of-benchmarks or recursively optimize the evaluation process.

**No benchmark, metric tuning or performance testing is part of Phases 1 or 2.** Start this phase only after the user explicitly authorizes it.

## Current project status

- Current phase: **Phase 1 — harness assembly complete for the initial supported scope**; PR #5 was merged at `6434934428b7ed5b3225c367965990bdea08a1bc` after its final CI run passed all three jobs.
- The CLI entry point is `scripts/run_harness.py`; configuration is supplied by an importable factory and provider dependencies remain caller-owned.
- Initial harness files exist under `harness/`; the unified `run()` entry point now requires an explicit `execution_path` and owns adapter lifecycle; see [Harness Assembly](docs/HARNESS.md).
- LRE and FrugalGPT native adapters and their source pins are recorded in [Module Freeze](docs/MODULE-FREEZE.md).
- RouterBench corpus was provisioned for later local use. The split manifest is currently generated by the combined experiment runner and is not yet a separately frozen Phase 2 input; no benchmark execution is authorized or running.
- No training is being performed in the current phase.
- No comparative benchmark is authorized or running.
- The LRE trace includes engine decisions and model calls. FrugalGPT trace scope is explicitly limited to native provider/model calls; score/stop internals remain upstream-owned and are a deferred observability enhancement, not fabricated by the adapter.
- Remaining non-blocking observability follow-up: FrugalGPT's internal score/stop decisions are not exposed by the current pinned API; retain the honest `native_model_calls_only` trace scope until a semantics-preserving source is available.
- The initial Phase 1 harness implementation is on `main`. Keep training as Phase 2 and comparative benchmarking as Phase 3, requiring explicit user authorization.

## Explicit non-goals for the current phase

- No new benchmark runs, local performance measurements or metric tuning.
- No training, scorer fitting or threshold calibration.
- No adapter-framework benchmark or benchmark-of-benchmarks.
- No rewrite of upstream algorithms.
- No automatic expansion into unrelated agent runtimes.
- No merge without explicit instruction.

