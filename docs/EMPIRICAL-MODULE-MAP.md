# Empirical Module Map

**Status:** source-level inventory with frozen role choices. Published evidence is not a common benchmark across projects; module-level attribution is marked explicitly. See [MODULE-FREEZE.md](MODULE-FREEZE.md) for the exact integration boundary.

## Selection matrix

| Responsibility | Candidate upstream module | Published evidence | Provisional choice | Caveat |
|---|---|---|---|---|
| Predictive router | LLM Routing Engine: `routing/learned.py` + `gateway/router.py` (`RouterGate`) | In its RouterBench held-out experiment: router-only 10.6% cost / 54.4% quality; router + cascade 80.3% / 95.0%, relative to always-strong. | **LLM Routing Engine RouterGate** | Medium. The router alone performed poorly; the measured benefit is the combined router+cascade system. |
| Alternative router | RouteLLM: `routellm/controller.py`, `routellm/routers/routers.py` and router families | Project reports large savings while retaining quality on MT-Bench/MMLU/GSM8K; LLMRouterBench reports RouteLLM +2.6% PerfGain / 11.4% CostSave against GPT-5 in its separate setup. | Runner-up / alternative | No single RouteLLM family can be called winner without per-family evidence under one protocol. |
| Sequential cascade policy | FrugalGPT: `src/FrugalGPT/llmcascade.py` + `src/FrugalGPT/llmchain.py` | Paper reports up to 98% lower cost at matched best-model performance on selected tasks; HEADLINES 98.3%, OVERRULING 73.3%, COQA 59.2%, AGNEWS 75.4%, SCIQ 52.3%. | **FrugalGPT LLMChain / LLMCascade** | Medium-high for the sequential cascade role. Task/model-pool-specific; original implementation expects trained strategy/scorer artifacts. Native `LLMCascade.load()` and `get_completion()` passed against the official HEADLINES scorer bundle in Actions run 46788839266; provider responses/costs were fixtures, not live API calls. |
| Answer verifier | LLM Routing Engine: `routing/verifier.py` + `gateway/verifier.py` (`VerifierParams`, `VerifierGate`) | Included in router+cascade 95.0% quality at 80.3% cost; full system+cache 95.0% at 70.1%. | **LLM Routing Engine VerifierGate** | No isolated verifier ablation in the headline table. Requires its matching embedding model, weights, and calibrated threshold. |
| Alternative answer scorer | FrugalGPT: `src/FrugalGPT/scoring.py` (`Score`) | Evaluated as part of FrugalGPT cascade results, not isolated in cited headline numbers. | Runner-up / task-specific alternative | Keep scorer and FrugalGPT cascade artifacts together. |
| Cache | LLM Routing Engine: `gateway/cache/semantic.py` + `gateway/cache/embedding.py` | Full system with cache: 70.1% cost / 95.0% quality and 22.3% cache hit rate in its seeded re-ask workload. | Optional; defer | Workload injected 30% Zipf-popular re-asks; latency was simulated. Semantic cache has collision and stale-answer risks. |
| Replay/model backend | LLM Routing Engine: `gateway/backends.py` (`ReplayBackend`, `ModelBackend`) | Replays recorded RouterBench responses/costs deterministically for known prompts. | **ReplayBackend** for fixtures and later evaluation | Not a live-serving performance result; token counts are estimated. |
| Benchmark/data, not runtime module | RouterBench and LLMRouterBench | RouterBench: >405K outcomes. LLMRouterBench: >400K instances, 21 datasets, 33 models, 10 baselines. | Evidence/data source only | These are benchmarks, not cascade agents or runtime modules. |

## Provisional Frankenstein composition

1. **Pre-generation router:** LLM Routing Engine `RouterGate`.
2. **Weak-model execution:** normalized model adapter; LRE `ReplayBackend` is a replay reference, not necessarily the production provider layer.
3. **Post-generation gate:** LLM Routing Engine `VerifierGate` with its own `VerifierParams`, embedding model, and calibrated threshold.
4. **Sequential cascade policy:** FrugalGPT `LLMChain` / `LLMCascade` is the leading alternative cascade controller. Do not stack two independent accept/escalate controllers blindly.
5. **Cache:** LRE `SemanticCache`, optional and outside the first end-to-end path.

**Integration status:** a real composition gate now runs the pinned LLM Routing Engine RouterGate and VerifierParams inside the generic CascadeEngine, using deterministic model-call fixtures. It exercises both weak-answer acceptance and escalation, and checks call order and accumulated cost. This validates a cross-module composition, not model quality or production embeddings. The lab also has two distinct FrugalGPT surfaces: `LLMChain.predict` for cached-response policy evaluation and `LLMCascade.get_completion` for native sequential generation with injected providers. The latter was executed with the official trained scorer/strategy artifacts in the original-artifact gate; provider generation remained fixture-based.

**Composition constraint:** LRE's native router/verifier pair now composes with the generic engine through a thin strategy; the engine retains model lifecycle and budget enforcement. FrugalGPT still combines cascade ordering and scoring, so treat it as an alternative owner of the cascade decision boundary unless a clean composition contract is proven. Preserve each upstream decision algorithm intact.

## What “winner” means

There is no defensible universal winner across these papers: workloads, model pools, quality metrics, cost denominators, and latency methods differ. These are role-specific integration candidates, not a claim that one project beat all others. Project-level metrics are not attributed to individual modules unless the paper provides an ablation.

## Upstream source inventory

| Project | Repository | Relevant source paths | License / integration note |
|---|---|---|---|
| LLM Routing Engine | https://github.com/mangnit/llm-routing-engine | `routing/learned.py`, `routing/verifier.py`, `gateway/router.py`, `gateway/verifier.py`, `gateway/cache/semantic.py`, `gateway/backends.py` | MIT. Pin commit and matching artifacts; dependencies vary by component. |
| FrugalGPT | https://github.com/stanford-futuredata/FrugalGPT | `src/FrugalGPT/llmcascade.py`, `src/FrugalGPT/llmchain.py`, `src/FrugalGPT/scoring.py` | Apache-2.0 (`LICENSE`; `setup.py` has a conflicting MIT classifier). Legacy dependencies and very large task-specific artifacts; isolate environment. |
| RouteLLM | https://github.com/lm-sys/RouteLLM | `routellm/controller.py`, `routellm/routers/routers.py`, router family modules | Apache-2.0. Multiple router families/checkpoints; choose based on evidence for the target workload. |
| RouterBench | https://github.com/withmartian/routerbench | `routers/*`, `evaluate_routers.py`, `evaluation/*` | MIT. Primarily benchmark infrastructure and recorded outcomes, not a production cascade controller. |
| LLMRouterBench | https://github.com/ynulihao/LLMRouterBench | Benchmark framework/data | Verify code and dataset licenses separately before reuse; evidence source at this stage. |

## Evidence interpretation

- LLM Routing Engine's 7,298 held-out requests included an injected 30% Zipf-popular re-ask workload. Its latency was simulated from token counts and fixed throughput/TTFT assumptions, not measured live-provider latency.
- FrugalGPT savings are selected-task results tied to specific models, labels, and trained strategy/scorer artifacts.
- RouteLLM results depend on preference data, model pairs, and thresholds. Its own paper and the LLMRouterBench comparison are separate protocols.
- Do not add percentages across projects or compare them as if measured on one dataset.
- Adapter tests establish compatibility only, not quality, savings, or latency.

## Sources

- FrugalGPT: https://arxiv.org/abs/2305.05176 and https://github.com/stanford-futuredata/FrugalGPT
- LLM Routing Engine: https://github.com/mangnit/llm-routing-engine
- RouteLLM: https://arxiv.org/abs/2406.18665 and https://github.com/lm-sys/RouteLLM
- RouterBench: https://arxiv.org/abs/2403.12031 and https://github.com/withmartian/routerbench
- LLMRouterBench: https://aclanthology.org/2026.findings-acl.1881/ and https://github.com/ynulihao/LLMRouterBench

## RouteLLM adapter decision (source inspection)

**Decision: defer a runtime adapter; retain RouteLLM as an alternative candidate.**

At the pinned public API shape inspected, `Controller` is not a narrow routing primitive: importing it also imports LiteLLM completion clients, while `routellm/routers/routers.py` eagerly imports PyTorch, Transformers, Hugging Face datasets, and all router-family implementations. The controller then constructs a selected router from a registry and exposes `route(prompt, threshold, ModelPair)`. That interface is reusable in principle, but its construction path couples otherwise distinct router families to a broad dependency stack.

The router families are not interchangeable artifact adapters:
- `mf` loads a model-pair-specific checkpoint and uses fixed model IDs / dimensions.
- `bert` and `causal_llm` require their own model/tokenizer checkpoints and have different inference costs.
- `sw_ranking` loads battle and embedding datasets and calls an embedding API during routing.
- `random` is a baseline, not a useful production module.

A generic adapter around `Controller` would therefore hide substantial family-specific bootstrap and artifact requirements. A family-specific MF adapter could be evaluated later, but it should be added only with a pinned commit, matching checkpoint, and a live test against the native `route` method. Do not wrap the whole Controller or silently substitute a local router implementation.

**Current selection:** keep LLM Routing Engine's RouterGate + VerifierGate as the first reusable routing/gating candidate because this repository already executes both native gates against pinned upstream weights in CI. Keep RouteLLM as a challenger, not as a currently integrated module.

## FrugalGPT artifact/bootstrap gate (verified)

The upstream README's documented bootstrap is not a lightweight CI fixture. For the original HEADLINES strategy it downloads:
- `HEADLINES.zip` from `lchen001/DataHolder` release `v0.0.1`: approximately 942 MiB, containing the strategy/scorer tree expected by `LLMCascade.load`.
- `HEADLINES.sqlite`: approximately 272 MiB, plus `qa_cache.sqlite` (approximately 0.1 MiB).
- The upstream `LLMCascade.__init__` constructs `LLMVanilla`; importing that module loads the GPT-2 tokenizer and the legacy provider/service configuration. `LLMCascade.load` then loads the JSON strategy and each scorer model from the artifact tree.

The DataHolder release `v0.0.3` also exposes model bundles around 1.1–1.4 GiB each, so changing to those artifacts is not a small fix. The FrugalGPT repository's pinned `LICENSE` is Apache-2.0; its `setup.py` advertises an MIT classifier, which conflicts with the actual license file. Treat the LICENSE file as the source of truth and retain this metadata discrepancy in the inventory.

**CI decision:** keep the ~942 MiB original-artifact gate opt-in rather than downloading the bundle in every routine test run. The specific HEADLINES v0.0.1 bundle was provisioned on a GitHub-hosted runner and the native artifact/inference gate subsequently passed in Actions run [46788839266](https://github.com/oigorbrito/agent-routing-lab/actions/runs/46788839266). The separate LLMChain live test does not itself establish scorer-artifact compatibility.


**Native cascade control-flow gate:** a second opt-in boundary test now imports the pinned upstream `LLMCascade.get_completion` method unchanged and verifies weak-answer rejection, escalation to the strong service, and accumulated costs through the adapter. It substitutes deterministic Score objects and providers, so this proves native orchestration compatibility only—not real scorer loading, trained policy quality, or task-artifact compatibility. The original artifact/inference gate subsequently passed in Actions run 46788839266; live provider integration and answer-quality validation remain out of scope.

**Artifact gate result — PASSED:** the opt-in workflow provisioned the official HEADLINES v0.0.1 bundle, then called pinned native `LLMCascade.load()` and `get_completion()` with the original loaded scorer models and deterministic provider fixtures. The harness isolates the unused legacy `LLMVanilla` provider bootstrap. This closes artifact loading and native inference compatibility for that exact HEADLINES bundle. It does **not** validate live provider APIs, billing, answer quality, or RouterBench scorer compatibility.
