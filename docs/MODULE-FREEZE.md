# Module freeze — v1

**Status: harness integration frozen for the initial supported scope; training artifacts and comparative evaluation remain separate downstream phases. Not a production-deployment certification.**

Freeze target: `feat/core-cascade-engine` at `a62565a49d0f8b4d3752c1004f5ac256a12e1f7e`.
Protocol: `adapter_lab.contract` v1 (`AdapterManifest`, `EvaluationRequest`, `EvaluationResult`, `Adapter.evaluate/close`).
This freeze records the modules and boundaries that actually exist. It does not claim that every candidate is composed into one decision path.

## Frozen primary composition

| Role | Frozen module | Upstream/source pin | Verified surface | Boundary |
|---|---|---|---|---|
| Execution lifecycle | `cascade.CascadeEngine` | Lab freeze target above | deterministic tests for call/depth/cost/time limits, retries, errors, traces | Owns invocation, limits, trace and termination; not an upstream research algorithm |
| Predictive router | LLM Routing Engine `gateway.router.RouterGate` | `mangnit/llm-routing-engine@0e1bf796e1d9599d33776d5ae5d9f91931df5c88` | native gate + committed weights; CI composition test | Caller supplies query embedding and model pair; no text embedding or provider call |
| Weak-answer verifier | LLM Routing Engine `routing.verifier.VerifierParams` | same LRE pin and matching verifier artifacts | native score + committed weights; weak accept/reject/escalate tests | Caller supplies answer embedding; threshold and embedding provenance must match trained artifacts |
| Model invocation seam | `cascade.Model` / `ModelResponse` | Lab freeze target above | deterministic fake-model tests | Provider implementations are not frozen or certified; fixture models are not live providers |

The primary executable path is therefore **LRE RouterGate → CascadeEngine model call → LRE VerifierParams for weak answers → engine escalation/termination**. It has been exercised end-to-end with genuine LRE decision code and weights, while model generation uses deterministic fixtures.

## Frozen native alternative — FrugalGPT

| Module | Upstream/source pin | Verified surface | Status |
|---|---|---|---|
| `LLMChain.predict` | `stanford-futuredata/FrugalGPT@2b23e6acbd4b39f71912816640dcc59e45aa4b5e` | native policy method with cached responses and caller-supplied scores | integrated adapter; not a scorer-training pipeline |
| `LLMCascade.load` + `LLMCascade.get_completion` + native `Score` | same FrugalGPT pin; official HEADLINES artifact from DataHolder release `v0.0.1` | original scorer artifact loaded and native cascade executed in Actions run [46788839266](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46788839266) | artifact/inference gate passed; provider calls were deterministic fixtures |

**Composition rule:** FrugalGPT's `LLMCascade` owns its sequential chain and score-based stopping policy. Do not stack it with LRE's router/verifier plus another accept/escalate controller in the same decision boundary. It remains a separate native alternative for later evaluation or a future deliberately designed composition. The current successful artifact gate is not live-provider validation or a quality benchmark.

## Deferred candidates

- **RouteLLM:** challenger only. No runtime adapter is frozen; its controller/family bootstrap and model-specific checkpoints need a separately scoped, family-specific integration gate.
- **LRE SemanticCache:** deferred. No cache module is in the primary path; cache workload, embedding, invalidation and collision policy need separate evidence.
- **LRE ReplayBackend:** replay/evaluation reference, not a production provider implementation.
- **Haystack Component conventions:** adapter design reference only; Haystack Pipeline is not a runtime dependency.
- **Other agents/runtimes (Pi, Qwen Code, Aider, etc.):** not part of this freeze because no verified native module adapter is present in this branch.

## Contract freeze

The following are frozen for the initial harness integration and must remain true in downstream phases:

1. Protocol version `1`; adapter IDs, upstream project/module, exact upstream commit, and declared capabilities are mandatory manifest fields.
2. Each adapter evaluates one request and returns structured output, duration, usage and metadata; `close()` releases adapter-owned resources.
3. Upstream algorithms, weights, thresholds, and decision semantics remain upstream-owned. Adapters translate inputs/outputs only.
4. Missing capabilities are not simulated. Provider calls, embeddings, scorer training, cache, and artifact provisioning must be identified explicitly as native, injected, fixture, or deferred.
5. The two native cascade policies remain distinct. FrugalGPT's native cascade must not be nested inside the LRE/CascadeEngine decision path.

## Known non-equivalences and constraints

- LRE routing/verifier decisions consume embeddings and its own trained artifacts. FrugalGPT's scorer/chain consumes query-answer scores and a task/model-specific trained chain. Their decision inputs are not interchangeable.
- FrugalGPT `LLMCascade` and the primary LRE+engine path each own a cascade decision boundary. Any later comparison must execute them as distinct policies over identical held-out candidate outcomes, not nest them.
- Published project metrics are context only. They are not lab results and cannot be combined across papers.

## Phase gates

### Phase 1 — harness assembly

- [x] Exact upstream commits recorded for integrated LRE and FrugalGPT modules.
- [x] Native LRE router/verifier composition integrated with pinned artifacts.
- [x] Original FrugalGPT scorer artifact loaded and native cascade executed.
- [x] Adapter protocol v1 and capability boundaries documented.
- [x] Deferred candidates explicitly separated from integrated modules.
- [x] Unified harness request/response and explicit execution paths delivered in PR #5.

Phase 1 is complete for the initial supported scope, subject to the roadmap and execution-guard documentation PRs being reviewed and consolidated.

### Phase 2 — training and artifact preparation (preparation gate complete; external artifact audit in progress)

- [x] Freeze the task/model pair, source dataset identity/hash, immutable row IDs, deterministic train/validation/test split, and pinned embedding snapshot.
- [x] Verify row alignment, split disjointness, and leakage boundaries; provision separate train, validation and test partitions with separate manifests.
- [x] Add a fail-closed Phase 2 entry point that accepts train/validation inputs only, validates before importing training stacks, and cannot receive a test path; disable the legacy combined runner.
- [x] Audit and pin the three incomplete weak-model train rows by immutable ID; exclude only those rows and retain the audit record.
- [ ] Prove exact RouterBench split and embedding-revision provenance for the existing LRE router/verifier weights before reuse; otherwise classify them as integration-only and produce missing RouterBench-specific artifacts through the user-selected external Jules schedule.
- [x] Classify the official FrugalGPT HEADLINES v0.0.1 bundle as task-specific and not reusable for RouterBench; train RouterBench-specific native Score artifacts externally if no compatible trained bundle exists.
- [ ] Calibrate native policy thresholds/chain configuration on validation only as part of the externally scheduled artifact job.
- [ ] Record source commits, dataset/split manifest hashes, model/embedding/scorer versions, configuration, seed, and per-artifact hashes in provenance metadata.
- [ ] Inject only provenance-validated artifacts into harness configuration without changing upstream algorithms.
- [x] Keep held-out test outcomes inaccessible to training and calibration procedures.

**Phase 2 exit:** all selected native modules initialize from explicit, reproducible artifacts; the harness configuration points to those artifacts; provenance and train/validation isolation are recorded. This does not authorize or imply comparative evaluation.

### Phase 3 — comparative benchmark (not started; explicit user authorization required)

- [ ] Execute both policies on the exact same held-out test IDs using frozen Phase 2 artifacts and configurations.
- [ ] Verify that no held-out outcome label enters a policy decision.
- [ ] Validate escalation cost accounting, quality, cost, escalation, and latency reporting on identical rows.
- [ ] Store results, split manifest, artifact hashes, and exact upstream commits for reproduction.

**Phase 3 remains NO-GO** until every Phase 3 gate is satisfied and the user explicitly authorizes the benchmark.

## Execution boundary and artifact reuse decision

`experiments/routerbench_personal_compare.py` remains disabled: it combines training/calibration with held-out evaluation and must not be used. `experiments/routerbench_train_only.py` is the dedicated Phase 2 entry point; it accepts train/validation inputs only, validates before importing training stacks, and requires the pinned local embedding snapshot. It has not been executed.

Existing LRE router/verifier weights prove native integration compatibility, but are **INTEGRATION-ONLY / NOT COMPATIBLE** with the frozen RouterBench Phase 2 workload: upstream config split counts (26,275 / 2,924 / 7,298) differ from the frozen corpus (26,266 / 2,925 / 7,303), the upstream training scripts do not provide immutable row-ID provenance, and the recorded embedding model has no immutable revision matching the pinned MiniLM snapshot. Regenerate RouterBench-specific LRE artifacts through the external Jules train-only schedule. The official FrugalGPT HEADLINES v0.0.1 scorer bundle passed native artifact loading/inference but is task/model-pool-specific and **NOT COMPATIBLE** as a RouterBench scorer. See [External Artifact Reuse](EXTERNAL-ARTIFACT-REUSE.md).

The user selected the external Jules (Google) schedule as the execution path for any missing RouterBench-specific artifacts. Repository CI does not trigger training. Any external run must receive only train/validation partitions and the train/validation manifest, preserve native `train_mf`, `train_verifier_head` and `Score.train` interfaces, calibrate on validation only, and emit provenance plus hashes. No training, calibration, held-out inference, or benchmark has been run by this documentation gate.

**Decision:** Phase 1 assembly and Phase 2 preparation tooling are complete for the documented scope. Phase 2 artifact audit/reuse and any missing externally scheduled artifact production remain outstanding. Phase 3 remains NO-GO pending frozen artifacts and explicit authorization.