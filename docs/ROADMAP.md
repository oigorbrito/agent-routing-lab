## Agentic MVP track — 2026-12-29 (branch review, not yet on main)

- **Scope:** offline, credential-free agentic MVP on `feature/agentic-mvp` (`docs/AGENTIC-MVP.md`): native Pydantic AI capabilities, ARL trajectory policy, BoxLite workspace, Pax CLI. Upstream pin `ba7d24e`.
- **Evidence levels (do not merge them):**
  1. *Compiles:* the `harness/agentic_mvp` and `tests/agentic_*` modules byte-compile.
  2. *Passes synthetic-model tests:* offline smoke, workspace, budget, policy, e2e and Pax tests, as recorded in `docs/AGENTIC-MVP.md`.
  3. *Not validated in operation:* real LLM providers, real costs and quality, production security, cross-process workspace resume, and paid inference. These remain out of scope.
- **Workflows:** `agentic-mvp.yml` and `agentic-boxlite-live.yml` now also run on pull requests to `main`.
- **Open decision:** this track and the maintenance statement of the 2026-12-04 status conflict. Until the owner decides, `main` remains in maintenance and this track is an unmerged candidate. No merge has been authorized.

## Current status — 2026-12-04 (scientific track closed; operational harness delivered)

- **Delivered (operational):** generic cascade harness, native LRE and FrugalGPT paths, CLI entry point, guarded HTTP provider boundary with aggregate budget, operator factory with external credential-free configuration.
- **Live evidence:** one authorized call through the real CLI returned `status=success` (`docs/BLOCO2-RUN01-RESULT.md`). Billing not reconciled. The model pair was a declared substitution, operational smoke only.
- **Scientific track closed:** the original benchmark cannot run with the frozen models (`docs/BLOCO3-SCIENTIFIC-CLOSURE.md`, section 3). The two Phase 2 audit items stay `NOT_VERIFIABLE`. No calibration or benchmark claim is made.
- **Deferred to the post-release backlog:** new calibration, comparative benchmark, optional experiments, NOT_VERIFIABLE closure (`docs/BACKLOG-POST-RELEASE.md`).
- **Release v0.0.1:** published on 2026-12-04, tag `v0.0.1`, commit `b4788af`. Checklist: `docs/RELEASE-CHECKLIST.md`. The project is in maintenance mode: no new development cycle is planned.

## Current verified status — 2026-12-04

Phase 1 harness assembly is complete for the supported initial scope. Phase 2 train/validation artifacts were produced, provenance-validated and hash-verified; the immutable package is retained through the PR verification workflow, and its local custody is documented in `docs/PHASE2-TRAINING-EVIDENCE.md`. PR #35 (merged into `main`) adds native provisioning and offline execution for both trained paths. Its latest required workflow [47251985853](https://github.com/oigorbrito/agent-routing-lab/actions/runs/47251985853) completed successfully with all four jobs passing. Native FrugalGPT and LRE smokes passed with synthetic provider/model fixtures. The branch also adds provider-neutral live configuration validation (disabled by default, explicit provider and external secret-variable reference, positive cost/call/timeout limits) and tests; this is not a provider SDK/client or per-call spend enforcement. No real provider calls or held-out/test access occurred.

PR [#35](https://github.com/oigorbrito/agent-routing-lab/pull/35) was merged into `main` on 2026-12-04 (merge commit `50aa889`) after its six required checks passed at head `a24523b`. PRs #48, #40, #41 and #47 were merged afterwards, each after CI passed on the head that included the then-current `main`. PR #34 is closed as superseded. PR #42 and issue #38 remain open as optional future work and are not blockers for v0.0.1. Phase 3 held-out comparative evaluation remains separately gated and requires explicit user authorization. Live provider connectivity, credentials, per-call cost enforcement, hosted serving, authentication, rate limits, retries, monitoring and production SLOs have not been exercised.

Reliability PRs #21, #22 and #23, and the previously listed #25 and #27, remain merged. See [Project Status and Remaining Work](PROJECT-STATUS-AND-REMAINING-WORK.md) for detailed evidence and operational limitations. The historical planning detail below should be read subject to this current status update.
---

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
| **RouterBench** | Dataset, recorded model outcomes and replay/evaluation conventions | Common workload and recorded outcomes for the later training/evaluation phase | Data/evidence source, not a runtime agent or routing module. The corpus, immutable train/validation/test partitions, train/validation-only manifest, test-only manifest, and pinned MiniLM snapshot are provisioned and hash-validated in the merged Phase 2 preparation gate. |
| **LLMRouterBench** | Baselines and comparative evaluation methodology | External evidence for candidate selection and later comparison design | Evidence source only; not a runtime module. |
| **Haystack Components** | Typed component contract and integration conventions | Adapter-contract design reference | Reuse the pattern only. Haystack Pipeline is not a runtime dependency. |

Detailed source paths, pins, evidence and caveats: [Empirical Module Map](docs/EMPIRICAL-MODULE-MAP.md). Exact integrated boundaries and upstream commits: [Module Freeze](docs/MODULE-FREEZE.md).

## Reliability and execution-control gates

The next independent engineering track is governed by [Reliability, Recovery, and Parallelism Evidence Gates](RELIABILITY-AND-PARALLELISM-GATES.md). It defines controlled model×harness comparisons, recovery tests under dirty/delegated state, reversibility-aware rollback, and analytical serial/parallel selection. These are design gates, not claims that the capabilities are already implemented or empirically validated. Work may proceed with synthetic offline fixtures while Phase 2 artifacts are pending; it must not alter the active Phase 2 run or access held-out RouterBench data.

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

## External execution status — Jules (2026-12-02)

Google's official Jules changelog says the service entered read-only mode on **2026-11-11** and will wind down on **2026-12-31**. The Jules API connectivity check on 2026-12-02 authenticated successfully with the configured API key, but the repository `oigorbrito/agent-routing-lab` was not returned as a connected source (Actions run [46901491699](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46901491699), failed at the repository-source check). The Sources API is read-only; sources are created through the Jules web interface.

Consequently, do not treat a new Jules train-only schedule as an available execution path or claim that RouterBench training/calibration can proceed there. If an already-created Jules scheduled task exists, its status and outputs must be checked explicitly; do not infer that it will execute or produce artifacts. Keep Phase 2 artifacts pending until compatible external artifacts are actually delivered and pass the validator. The user has authorized the fresh-training track; selecting a paid provider or incurring paid compute/provider-inference costs still requires explicit provider and budget confirmation.

Official references: [Jules Turndown announcement](https://jules.google/docs/changelog/2026-10-29) · [Jules Sources API](https://jules.google/docs/api/reference/sources/).

## Parallel artifact-reuse and training tracks (user-approved, 2026-12-02)

The user has authorized **both** tracks to proceed in parallel:

1. **Reuse audit:** search for existing trained artifacts and accept them only after exact task, model-pair, upstream revision, input-feature, embedding revision, train/validation split, configuration and hash compatibility is proven.
2. **Fresh training:** prepare and execute a separate train-only workflow for any missing RouterBench-specific artifacts, using only the frozen train/validation partitions and manifest. Preserve native upstream training APIs and emit complete provenance and hashes.

The initial public-artifact search found candidates, but none is currently cleared for reuse:
- The pinned LRE upstream bundle is integration-compatible, but its recorded split counts differ from the frozen project split and its embedding config lacks the immutable revision used by this project; classify as integration-only.
- Public RouteLLM pretrained routers are trained for the GPT-4-1106-preview / Mixtral-8x7B pair, not this frozen model pair; classify as integration/reference only.
- Public LLMRouterBench reproduction results use a different benchmark workload and model pool; they are methodological references, not RouterBench Phase 2 artifacts.

Jules is read-only during its announced sunset period and is not the fresh-training execution route. The user has authorized the second track, but has not selected a paid provider or spending limit. Prepare a portable, reproducible train-only handoff and keep execution within already available, non-paid resources until a concrete execution environment is available. Do not start paid compute, provider inference, or training that incurs charges without an explicit budget/provider confirmation. Never use test rows for training or calibration. Phase 3 held-out evaluation remains separately gated.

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

### Phase 2 — training, artifacts and offline runtime bootstrap (ARTIFACTS VALIDATED; OFFLINE RUNTIME ACCEPTED; TRAINING-LOG EVIDENCE ARCHIVED)

**Goal:** produce task/model-pool-specific artifacts and provision both native runtime paths, with a process-level boundary that cannot access held-out test outcomes. The historical checklist below records the original plan; completed runtime acceptance is evidenced by PR #35 and its green CI.

- [x] Provision physically separate RouterBench train, validation and test JSONL partitions with per-file SHA-256.
- [x] Emit a train/validation-only manifest that contains no test row IDs, test path or test outcomes; emit a separate test-only manifest for the later evaluator.
- [x] Add a fail-closed validator whose interface accepts only train rows, validation rows and the train/validation-only manifest.
- [x] Add a Phase 2 trainer entry point that accepts no test path, validates its inputs before importing training stacks, and calls pinned native LRE lower-level trainers rather than test-evaluating CLI wrappers.
- [x] Preserve FrugalGPT's native `Score.train`, optimizer and `LLMChain` configuration interfaces; scorer inference in Phase 2 is limited to validation rows.
- [x] Disable the legacy combined runner so it cannot accidentally cross from training/calibration into held-out evaluation.
- [x] Review the automatic CI gate for the partition writer, fail-closed input validator and train-only entry point (merged PR #8 CI run `46818711169`, all three jobs passed).
- [x] Audit candidate responses in the pinned RouterBench artifact; exclude the three immutable train rows with empty weak-model answers, record their IDs/reasons in the full audit manifest, and fail closed on any changed exclusion set. Validation/test rows remain unchanged.
- [x] Audit external LRE router/verifier artifacts: upstream split counts differ from the frozen RouterBench corpus, no immutable row-ID manifest is supplied, and no immutable MiniLM revision is recorded; classify existing weights as integration-only and not reusable for this workload.
- [x] Audit the pinned official FrugalGPT repository/data/config inventory: available task bundles cover AGNEWS, COQA, HEADLINES, OVERRULING and SCIQ; no RouterBench task/model-pool artifact is present. The loaded HEADLINES v0.0.1 bundle is not reusable for RouterBench.
- [ ] If compatible RouterBench artifacts are unavailable, produce only the missing artifacts through an available non-paid train-only execution environment where feasible; preserve native upstream algorithms and interfaces. Any paid provider or compute use requires explicit provider and budget confirmation. Jules is read-only and unavailable for new training.
- [ ] Calibrate native policy thresholds/chain configuration on validation data only, as part of the externally scheduled Phase 2 artifact job.
- [ ] Store artifact provenance: source commits, model IDs, embedding/scorer versions, training row manifest, configuration and hashes.
- [ ] Keep test outcomes isolated from training and calibration.
- [ ] Inject the resulting artifacts into the harness configuration without changing upstream algorithms.

**External-artifact-first execution rule:** first audit already-trained external artifacts for exact task/model-pair/upstream/embedding/split provenance and reuse only those proven compatible. Existing LRE upstream weights remain integration-compatible but are not yet proven to match this frozen RouterBench split and MiniLM revision; the official FrugalGPT HEADLINES bundle is task-specific and is not a RouterBench scorer. If compatible RouterBench artifacts are not available, execute the already-authorized fresh train-only track through an available non-paid environment where feasible. Jules entered read-only mode on 2026-11-11 and is scheduled to wind down on 2026-12-31. Do not incur paid provider or compute costs without explicit provider and budget confirmation; repository CI must never trigger training. See [External Artifact Reuse](docs/EXTERNAL-ARTIFACT-REUSE.md). Keep test inputs physically unavailable to training. Phase 3 remains separate and requires explicit authorization.

**Exit:** every selected module can be initialized from explicit, reproducible artifacts and the harness configuration points to those artifacts. No comparative benchmark is implied by successful training.

### Phase 3 — comparative benchmark (LAST; requires explicit authorization)

- Only begin after harness assembly and training are complete.
- Use the immutable held-out test rows and common cost/quality accounting.
- Compare the assembled LRE path, native FrugalGPT path and agreed baselines on identical inputs.
- Preserve traces and provenance; attribute component effects only when supported by controlled comparisons.
- Do not run a benchmark-of-benchmarks or recursively optimize the evaluation process.

**No benchmark, metric tuning or performance testing is part of Phases 1 or 2.** Start this phase only after the user explicitly authorizes it.

## Current project status

- Current phase: **Phase 2 — training/artifact-preparation tooling**. Phase 1 harness assembly is complete for the initial supported scope; PR #5 was merged at `6434934428b7ed5b3225c367965990bdea08a1bc` after its final CI run passed all three jobs.
- The CLI entry point is `scripts/run_harness.py`; configuration is supplied by an importable factory and provider dependencies remain caller-owned.
- Initial harness files exist under `harness/`; the unified `run()` entry point now requires an explicit `execution_path` and owns adapter lifecycle; see [Harness Assembly](docs/HARNESS.md).
- LRE and FrugalGPT native adapters and their source pins are recorded in [Module Freeze](docs/MODULE-FREEZE.md).
- RouterBench provisioning now emits separate train/validation/test partitions, a train/validation-only manifest and a test-only manifest; Phase 2 input validation does not accept a test path. The full manifest remains an audit artifact, not a training input. The pinned corpus audit found three empty weak-model answers in train only; those rows are excluded by immutable ID, and the final retained split counts are 26,266 train / 2,925 validation / 7,303 test.
- `experiments/routerbench_train_only.py` is the dedicated Phase 2 entry point. It calls native LRE lower-level trainers and native FrugalGPT scorer/optimizer APIs; it has not been executed. The provisioner removes only the three pinned incomplete training rows; the train-only validator and entry point independently reject any remaining missing/placeholder candidate response. The entry point requires the pinned local embedding snapshot.
- The legacy `experiments/routerbench_personal_compare.py` combined runner is disabled and fails closed. The offline Phase 3 evaluator and HarnessResponse run-record normalizer are implemented and covered by synthetic tests in PR #12; the evaluator distinguishes observed provider-call cost from historical candidate reference quality and explicitly marks generated-answer quality as not measured. No held-out inference or empirical test evaluation has been run. The pinned FrugalGPT upstream inventory audit found no RouterBench-specific scorer/strategy bundle; external task-specific bundles are not reusable.
- No RouterBench training or calibration has been performed in this repository. The user previously selected an external Jules (Google) schedule for missing RouterBench-specific artifact production, but Jules entered read-only mode on 2026-11-11 and is scheduled to wind down on 2026-12-31. The user has authorized a fresh train-only track in parallel with artifact reuse auditing; the concrete provider and spending limit remain unspecified. First preference remains reuse of externally trained artifacts only when exact provenance and compatibility are proven. The Jules schedule is not invoked by repository CI.
- Phase 3 evaluator implementation is complete and its CI gate passed in PR #12 (run `46884580994`, all three jobs successful). Comparative benchmark execution remains gated: RouterBench-specific Phase 2 training/calibration artifacts are still pending, and no held-out inference or empirical benchmark is running.
- The LRE trace includes engine decisions and model calls. FrugalGPT trace scope is explicitly limited to native provider/model calls; score/stop internals remain upstream-owned and are a deferred observability enhancement, not fabricated by the adapter.
- Remaining non-blocking observability follow-up: FrugalGPT's internal score/stop decisions are not exposed by the current pinned API; retain the honest `native_model_calls_only` trace scope until a semantics-preserving source is available.
- The initial Phase 1 harness implementation is on `main`. Keep training as Phase 2 and comparative benchmarking as Phase 3, requiring explicit user authorization.

## Explicit non-goals for the current phase

- No new benchmark runs, local performance measurements or metric tuning.
- No training, scorer fitting or threshold calibration until the Phase 2 preparation gate is accepted.
- No adapter-framework benchmark or benchmark-of-benchmarks.
- No rewrite of upstream algorithms.
- No automatic expansion into unrelated agent runtimes.
- No merge without explicit instruction.



## Parallel progress policy — external cost/quota dependency

The pending Jules/Google training and calibration task is a scoped external dependency, not a global project gate. It remains `PENDING_EXTERNAL` until RouterBench-specific LRE and FrugalGPT artifacts are delivered and validated. Lack of API budget, quota, credentials, or an available external schedule must not stop independent repository work.

While those artifacts are pending, continue:
- implement the Phase 3 evaluator and its input/provenance validation;
- add deterministic tests with synthetic fixtures only;
- improve the offline harness, adapter contracts, observability, documentation, and CI;
- prepare reports and metric aggregation code without reading held-out rows.

The evaluator may be implemented and tested with synthetic fixtures now. It must not run against the real held-out test partition, perform held-out inference, or emit benchmark metrics until Phase 2 artifacts pass the real artifact validator and the evaluation configuration is frozen. Implementation can advance independently while empirical execution remains gated.

Required CI must remain offline and must not require paid provider APIs, Jules, model-training quotas, or live model credentials. Any live/cost-bearing checks must be opt-in and must not block ordinary development.

**Gate semantics:** a missing external artifact blocks only tasks that consume that artifact. It does not block code implementation, offline tests, documentation, or unrelated project milestones. Report the exact blocked task rather than marking the entire project NO-GO.


## Independent reliability track (DESIGN BASELINED; IMPLEMENTATION PENDING)

- [x] Define a controlled 2×2 model/harness comparison protocol and provenance requirements.
- [x] Define dirty-workspace, delegated-write and interrupted-operation recovery scenarios.
- [x] Define reversibility classes and conservative three-way rollback requirements.
- [x] Define an analytical serial/parallel threshold with serial fallback when estimates are missing.
- [ ] Independently verify the supplied primary research sources and archive exact versions/methods before treating their numerical findings as verified evidence.
- [ ] Implement synthetic tests for conditional rollback and dirty-state preservation.
- [ ] Implement deterministic recovery fault-injection tests.
- [ ] Implement and test a pure conditional-parallelism policy; do not enable actual concurrent execution until cancellation, ownership and merge semantics are specified.
- [ ] Design a controlled 2×2 evaluation after model/harness versions and evaluation protocol are frozen.

This track is independent of Phase 2 training. No held-out evaluation, paid compute or live provider inference is authorized by this roadmap update.
