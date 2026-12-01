# External benchmark evidence for the model-cascade harness

**Status:** research synthesis; no benchmark was run by this repository as part of this document.

**Purpose:** use published benchmark results and externally reported experiments to shape the harness architecture and initial policy capabilities. These results are evidence for design choices, not claims about this repository's performance.

## Executive synthesis

The external evidence supports a harness with multiple independent decision mechanisms rather than one monolithic router:

1. **Pre-generation routing** can avoid expensive calls when query-level signals predict that a stronger model is needed.
2. **Post-generation verification** can inspect the actual weak-model answer and escalate only when the answer fails a quality gate.
3. **Model complementarity** matters: a cheaper model can be correct where a stronger model is wrong, so model ordering and selection should not be treated as a simple capability ladder.
4. **Simple baselines are mandatory.** More complex learned routers do not reliably beat simple routing under unified evaluation.
5. **Cost, quality, and latency are separate constraints.** A policy that saves money may add serial latency; the engine must make those trade-offs explicit.
6. **Caching is an optional optimization, not a prerequisite for the cascade core.** Similarity alone is unsafe as a correctness guarantee.

## Evidence register

### 1. RouterBench — common workload and precomputed model outcomes

- **Source:** Hu et al., *RouterBench: A Benchmark for Multi-LLM Routing System* (2024).
- **Published evidence:** more than 405K precomputed inference outcomes from multiple LLMs, across 8 datasets / 64 tasks in the paper's reported setup.
- **What it contributes:** a common workload with model outputs and quality/cost information, enabling routing comparisons without calling live providers.
- **Harness implication:** support replayable model outcomes as a model backend, but preserve the distinction between recorded outputs/costs and live inference.
- **Limit:** a precomputed benchmark cannot provide real serving latency for a new runtime path. Any latency field must retain its provenance.

References:
- Paper: https://arxiv.org/abs/2403.12031
- Dataset/code: https://github.com/withmartian/routerbench

### 2. FrugalGPT — sequential cascades and answer-quality gates

- **Source:** Chen, Zaharia, and Zou, *FrugalGPT: How to Use Large Language Models While Reducing Cost and Improving Performance* (TMLR 2024).
- **Published headline:** on selected tasks, FrugalGPT matched the best individual model's performance with up to 98% lower inference cost, and in another reported setting improved accuracy over GPT-4 by 4% at the same cost.
- **Dataset-specific matched-performance savings in the paper:** HEADLINES 98.3%; OVERRULING 73.3%; COQA 59.2%; AGNEWS 75.4%; SCIQ 52.3%.
- **Mechanism:** sequentially call models and use a generation-quality scorer to decide whether to stop or continue. The paper also uses model-pair complementarity (maximum performance improvement) to prune unpromising cascade orders.
- **Harness implication:** the engine needs typed CALL / ACCEPT / RETRY / ABORT actions, multi-step model order, a verifier signal, and explicit call/cost budgets.
- **Limits:** results are task- and model-pool-specific; the original API prices and model lineup are historical. Do not copy its thresholds or cost figures as current defaults.

References:
- Paper: https://arxiv.org/abs/2305.05176
- TMLR publication: https://openreview.net/forum?id=cSimKw5p6R

### 3. RouteLLM — preference-trained routing before generation

- **Source:** Ong et al., *RouteLLM: Learning to Route LLMs with Preference Data* (2024/2025).
- **Published result:** reported cost reductions versus always using GPT-4 of over 85% on MT-Bench, 45% on MMLU, and 35% on GSM8K while retaining 95% of GPT-4 performance.
- **Mechanism:** train routers from preference data to choose between stronger and weaker models before generation.
- **Harness implication:** strategy interface must support a pre-generation decision that can route directly to a stronger tier, without requiring a weak-model call first.
- **Limit:** results depend on preference data, model pair, benchmark, and threshold. They are not universal routing guarantees.

References:
- Berkeley project: https://sky.cs.berkeley.edu/project/routellm/
- Code and benchmark notes: https://github.com/lm-sys/RouteLLM

### 4. LLM Routing Engine — layered router + verifier + cascade + cache

- **Source:** public implementation and results in https://github.com/mangnit/llm-routing-engine
- **Reported workload:** held-out 7,298 requests from RouterBench, with a seeded workload containing 30% Zipf-popular re-asks and jittered sampling parameters.
- **Reported cost / quality relative to always-strong:**
  - always-weak: 1.4% cost, 40.9% quality;
  - random mix: 85.6% cost, 91.0% quality;
  - router only: 10.6% cost, 54.4% quality;
  - router + cascade: 80.3% cost, 95.0% quality;
  - full system with cache: 70.1% cost, 95.0% quality;
  - pair oracle: 59.8% cost, 103.6% quality.
- **Reported diagnostic:** the router alone performed poorly at its deployed operating point; the verifier/cascade recovered weak-tier failures. The full system reported 22.3% cache hit rate and zero cache errors under its configured certification procedure.
- **Critical latency caveat:** model latency was simulated from completion-token counts and fixed per-tier throughput/TTFT assumptions; it was not measured from real provider calls. The workload's re-asks were injected to study cache behavior.
- **Harness implication:** preserve distinct pre-generation router and post-generation verifier interfaces; do not assume the router alone is sufficient. Keep cache outside the minimum viable cascade path. Keep latency provenance explicit.
- **Limit:** these are the upstream project's self-reported results on its own configuration/workload, not an independent replication or a result for this repository.

Reference:
- Results and methodology: https://github.com/mangnit/llm-routing-engine

### 5. LLMRouterBench — latest unified comparison and caution against complexity

- **Source:** Li et al., *LLMRouterBench: A Massive Benchmark and Unified Framework for LLM Routing* (Findings of ACL 2026).
- **Scale:** over 400K instances, 21 datasets, 33 models, and 10 routing baselines; the paper reports both performance-oriented and performance-cost settings.
- **Published findings:** model complementarity is confirmed, but many methods have similar performance under unified evaluation; several recent and commercial routers do not reliably outperform simple baselines. A substantial gap to the oracle remains, driven primarily by model-recall failures. Larger model ensembles show diminishing returns compared with careful model curation. The benchmark also supports latency-aware analysis.
- **Published performance-cost comparison against GPT-5:** Avengers-Pro reported +4.0% PerfGain and 31.7% CostSave; GraphRouter +2.8% PerfGain but -19.7% CostSave; RouteLLM +2.6% PerfGain and 11.4% CostSave. FrugalGPT (-9.5%), HybridLLM (-12.7%), and OpenRouter (-24.7%) did not match the Best Single accuracy, so the paper does not report cost savings for them. Avengers-Pro had the lowest reported ParetoDist (0.001) among the listed methods.
- **Harness implication:** make baseline policies first-class, keep model pools configurable and curated, and avoid assuming that a learned router or a larger ensemble is automatically better. Treat cost savings as valid only when the policy meets the stated quality constraint; a lower cost with lower quality is not a cost-saving win.
- **Limit:** aggregate benchmark findings do not establish a universally best model pair, threshold, or cascade policy for every workload.

References:
- ACL Anthology: https://aclanthology.org/2026.findings-acl.1881/
- Paper: https://aclanthology.org/2026.findings-acl.1881.pdf
- Dataset/code: https://github.com/ynulihao/LLMRouterBench

## Architecture decisions derived from the evidence

The harness should expose independent strategy stages, while the engine remains the sole owner of execution:

| Capability | Decision stage | Engine behavior |
|---|---|---|
| Predictive router | Before generation | Choose weak or strong model |
| Weak-first cascade | After weak generation | Ask verifier; accept or escalate |
| Retry policy | After failed/invalid result | Retry within configured limits |
| Abort policy | Any decision point | Stop with explicit terminal reason |
| Cache | Before model invocation; optional extension | Return a cached result only under an explicit cache contract |
| Baselines | Strategy implementations | Always-weak, always-strong, random, fixed weak-first |

### Required contracts

- **Model adapter:** one model invocation; returns output, token usage, duration, cost, and provenance.
- **Strategy:** receives only decision-time information; returns a typed action and reason; never invokes a provider.
- **Verifier:** scores the actual candidate answer using task-appropriate evidence; must not read held-out evaluator labels.
- **Evaluator:** scores completed runs against reference outcomes after execution; must remain isolated from strategy inputs.
- **Cascade engine:** owns model calls, retries, escalation, budgets, stop conditions, traces, and finalization.

### Evidence and provenance rules

Every imported external result must record:
- source paper/repository and exact URL;
- publication/revision date when available;
- benchmark and dataset version;
- model pool and model-pair identity;
- split and evaluation protocol;
- metric definition and baseline denominator;
- whether costs are measured, replayed, or projected;
- whether latency is measured, simulated, or unavailable;
- known workload manipulations and limitations.

Never merge numbers from different benchmarks into one leaderboard unless the datasets, model pool, metric definitions, and evaluation protocols are demonstrably comparable.

## What we will do now — and what we will not do

**Now:**
- use this evidence to define the harness interfaces, policy extension points, configuration shape, and trace/provenance schema;
- treat published results as external evidence and architectural priors;
- keep imported benchmark claims separate from results produced by this repository.

**Not now:**
- no benchmark execution;
- no dataset download or training;
- no new performance measurements;
- no claims that this harness reproduces the published results.

A future local benchmark is a separate, explicitly approved activity. It is not a prerequisite for implementing the harness from this external evidence.
