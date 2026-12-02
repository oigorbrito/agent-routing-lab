# Module freeze — v1

**Status: frozen for benchmark preparation, not for production deployment.**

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

**Composition rule:** FrugalGPT's `LLMCascade` owns its sequential chain and score-based stopping policy. Do not stack it with LRE's router/verifier plus another accept/escalate controller in the same decision boundary. It remains a separate native alternative for comparative evaluation or a future deliberately designed composition. The current successful artifact gate is not live-provider validation or a quality benchmark.

## Deferred candidates

- **RouteLLM:** challenger only. No runtime adapter is frozen; its controller/family bootstrap and model-specific checkpoints need a separately scoped, family-specific integration gate.
- **LRE SemanticCache:** deferred. No cache module is in the primary path; cache workload, embedding, invalidation and collision policy need separate evidence.
- **LRE ReplayBackend:** replay/evaluation reference, not a production provider implementation.
- **Haystack Component conventions:** adapter design reference only; Haystack Pipeline is not a runtime dependency.
- **Other agents/runtimes (Pi, Qwen Code, Aider, etc.):** not part of this freeze because no verified native module adapter is present in this branch.

## Contract freeze

The following are frozen for benchmark preparation:

1. Protocol version `1`; adapter IDs, upstream project/module, exact upstream commit, and declared capabilities are mandatory manifest fields.
2. Each adapter evaluates one request and returns structured output, duration, usage and metadata; `close()` releases adapter-owned resources.
3. Upstream algorithms, weights, thresholds, and decision semantics remain upstream-owned. Adapters translate inputs/outputs only.
4. Missing capabilities are not simulated. Provider calls, embeddings, scorer training, cache, and artifact provisioning must be identified explicitly as native, injected, fixture, or deferred.
5. The benchmark harness owns dataset/split provenance, common outcome labels, cost accounting, aggregation, and reporting. It must not feed held-out outcome labels into policy decisions.

## Known non-equivalences and no-go constraints

- LRE routing/verifier decisions consume embeddings and its own trained artifacts. FrugalGPT's scorer/chain consumes query-answer scores and a task/model-specific trained chain. Their decision inputs are not interchangeable.
- FrugalGPT `LLMCascade` and the primary LRE+engine path each own a cascade decision boundary. A comparison must execute them as distinct policies over identical held-out candidate outcomes, not nest one inside the other.
- No common corpus, score-generation pipeline, and disjoint train/validation/test artifacts have yet been demonstrated for both policies. The head-to-head quality/cost benchmark remains **NO-GO** until the gates in [COMPARATIVE-EVALUATION.md](COMPARATIVE-EVALUATION.md) pass.
- Published project metrics are context only. They are not lab results and cannot be combined across papers.

## Freeze exit criteria

- [x] Exact upstream commits recorded for integrated LRE and FrugalGPT modules.
- [x] Native LRE router/verifier composition tested with committed upstream artifacts.
- [x] Original FrugalGPT scorer artifact loaded and native cascade executed.
- [x] Adapter protocol v1 and capability boundaries documented.
- [x] Deferred candidates explicitly separated from integrated modules.
- [ ] Shared benchmark corpus and immutable row IDs selected.
- [ ] Train/validation/test split manifest and leakage checks implemented.
- [ ] FrugalGPT scorer predictions and LRE embeddings generated without held-out-label leakage.
- [ ] Cost, quality, escalation, and latency accounting validated on identical test rows.

**Decision:** module freeze is complete for the current two native integration families and the generic execution lifecycle. Proceed to benchmark *preparation only*. Do not run or report comparative performance until every unchecked benchmark gate is closed.
